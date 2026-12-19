"""Simule l'activité de SupportAI en écrivant dans PostgreSQL ; Debezium capte chaque changement.

    python -m data_generator.simulate_stream --duration 120 --rate 3
    python -m data_generator.simulate_stream --one --category Paiement --priority Élevée
"""
import argparse
import random
import time
from datetime import datetime, timezone

import numpy as np

from data_generator.generate_history import (CATEGORIES, CATEGORY_WEIGHTS, CHANNEL_WEIGHTS, CHANNELS,
                                             N_AGENTS, PRIORITIES, PRIORITY_WEIGHTS, SENTENCES, TITLES)
from spark.common import connect


class Simulator:
    def __init__(self, cur, seed: int | None):
        self.cur, self.rng = cur, random.Random(seed)
        self.next_id = {}
        for name in ("tickets", "ticket_events", "feedbacks"):
            cur.execute(f"SELECT coalesce(max(id), 0) FROM support.{name}")
            # Plage réservée au flux : aucune collision avec les identifiants de l'historique.
            self.next_id[name] = max(cur.fetchone()[0] + 1, 1_000_000_001)
        self.counts: dict[str, int] = {}

    def new_id(self, name: str) -> int:
        value = self.next_id[name]
        self.next_id[name] += 1
        return value

    def event(self, ticket: int, actor: int, action: str, detail: str | None = None) -> None:
        self.cur.execute(
            "INSERT INTO support.ticket_events (id, ticket_id, actor_id, action, detail, created_at)"
            " VALUES (%s, %s, %s, %s, %s, clock_timestamp())",
            (self.new_id("ticket_events"), ticket, actor, action, detail))
        self.counts[action] = self.counts.get(action, 0) + 1

    def pick(self, condition: str):
        self.cur.execute(f"SELECT id, owner_id, assigned_to_id, priority FROM support.tickets "
                         f"WHERE {condition} ORDER BY random() LIMIT 1")
        return self.cur.fetchone()

    def create(self, category: str | None = None, priority: str | None = None,
               anomaly: bool = False) -> int:
        category = category or self.rng.choices(CATEGORIES, CATEGORY_WEIGHTS)[0]
        weights = PRIORITY_WEIGHTS[CATEGORIES.index(category)]
        priority = priority or self.rng.choices(PRIORITIES, weights)[0]
        ticket, owner = self.new_id("tickets"), self.rng.randint(1000, 5000)
        size = int(np.clip(round(1.2 + 1.9 * self.rng.lognormvariate(0, .65)), 1, 14))
        text = " ".join(SENTENCES[i % len(SENTENCES)] for i in range(size))
        self.cur.execute(
            "INSERT INTO support.tickets (id, title, description, status, category, priority, channel,"
            " owner_id, created_at, updated_at) VALUES (%s, %s, %s, 'Ouvert', %s, %s, %s, %s,"
            " clock_timestamp(), clock_timestamp())",
            (ticket, TITLES[category], f"{TITLES[category]}. {text}",
             "Inconnue" if anomaly else category, priority,
             self.rng.choices(CHANNELS, CHANNEL_WEIGHTS)[0], owner))
        self.event(ticket, owner, "créé")
        return ticket

    def update(self, ticket: int, assignments: str, values: tuple = ()) -> None:
        self.cur.execute(f"UPDATE support.tickets SET {assignments}, updated_at = clock_timestamp() "
                         "WHERE id = %s", (*values, ticket))

    def step(self) -> None:
        action = self.rng.choices(
            ["create", "take", "resolve", "reprioritise", "reopen", "close", "rate", "anomaly"],
            [38, 22, 18, 5, 3, 5, 7, 2])[0]
        agent = self.rng.randint(1, N_AGENTS)
        if action in ("create", "anomaly"):
            self.create(anomaly=action == "anomaly")
        elif action == "take" and (row := self.pick("status = 'Ouvert'")):
            self.update(row[0], "status = 'En cours', assigned_to_id = %s", (agent,))
            self.event(row[0], agent, "pris en charge")
        elif action == "resolve" and (row := self.pick("status = 'En cours'")):
            self.update(row[0], "status = 'Résolu', resolved_at = clock_timestamp(), "
                                "resolved_by_id = assigned_to_id")
            self.event(row[0], row[2], "réponse envoyée (résolu)")
        elif action == "reprioritise" and (row := self.pick(
                "status = 'Ouvert' AND priority IN ('Basse', 'Normale')")):
            new = PRIORITIES[PRIORITIES.index(row[3]) + 1]
            self.update(row[0], "priority = %s", (new,))
            self.event(row[0], agent, "priorité modifiée", f"{row[3]} → {new}")
        elif action == "reopen" and (row := self.pick("status = 'Résolu'")):
            self.update(row[0], "status = 'En cours', resolved_at = NULL")
            self.event(row[0], row[1], "rouvert par le client")
        elif action == "close" and (row := self.pick("status = 'Résolu'")):
            self.update(row[0], "status = 'Fermé', closed_at = clock_timestamp()")
            self.event(row[0], row[1], "fermé")
        elif action == "rate" and (row := self.pick(
                "status IN ('Résolu', 'Fermé') AND id NOT IN (SELECT ticket_id FROM support.feedbacks)")):
            rating = 9 if self.rng.random() < .05 else self.rng.choices([1, 2, 3, 4, 5], [5, 9, 24, 37, 25])[0]
            self.cur.execute(
                "INSERT INTO support.feedbacks (id, ticket_id, client_id, agent_id, rating, created_at)"
                " VALUES (%s, %s, %s, %s, %s, clock_timestamp())",
                (self.new_id("feedbacks"), row[0], row[1], row[2], rating))
            self.counts["évaluation"] = self.counts.get("évaluation", 0) + 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--duration", type=int, default=120, help="durée en secondes")
    parser.add_argument("--rate", type=float, default=3, help="opérations par seconde")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--one", action="store_true", help="crée un seul ticket et affiche son id")
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--priority", choices=PRIORITIES)
    args = parser.parse_args()

    cnx = connect("support_ops", "source_app")
    cnx.autocommit = False
    with cnx.cursor() as cur:
        simulator = Simulator(cur, args.seed)
        if args.one:
            ticket = simulator.create(args.category, args.priority)
            cnx.commit()
            print(f"Ticket {ticket} créé à {datetime.now(timezone.utc).isoformat(timespec='seconds')}")
            return
        end = time.monotonic() + args.duration
        while time.monotonic() < end:
            simulator.step()   # ticket et événement dans la même transaction, comme SupportAI
            cnx.commit()
            time.sleep(simulator.rng.expovariate(args.rate))
    print(f"Simulation terminée : {simulator.counts}")


if __name__ == "__main__":
    main()
