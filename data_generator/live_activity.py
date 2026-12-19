"""Activité de fond RÉALISTE : fait vivre la source PostgreSQL au rythme de l'historique.

`simulate_stream` produit des rafales de démonstration : ses tickets sont résolus en quelques minutes,
sans rapport avec la charge. Ici, arrivées et durées suivent les mêmes lois que
`generate_history` (heure, jour, saison, file d'attente, catégorie, priorité, conseiller).
Chaque ticket a un déroulé fixé par son identifiant : relancer le programme ne change rien au passé.

    python -m data_generator.live_activity              rattrape l'activité jusqu'à maintenant
    python -m data_generator.live_activity --follow     puis continue au rythme normal
"""
import argparse
import json
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np

from data_generator import generate_history as g
from spark.common import LANDING, conf, connect

HOUR = g.HOUR
FIRST_LIVE_ID = 1_000_000_000


def stamp(seconds: float) -> datetime:
    return datetime.fromtimestamp(seconds, timezone.utc)


class Demand:
    """Intensité et file d'attente de l'historique, prolongées au-delà de sa date d'extraction."""

    def __init__(self, manifest: dict, until: float):
        days = conf()["generation"]["history_days"]
        self.as_of = datetime.fromisoformat(manifest["as_of"]).timestamp()
        self.start = np.floor(self.as_of / HOUR) * HOUR - days * 24 * HOUR
        past = days * 24
        hours = past + max(1, int((until - self.as_of) // HOUR) + 2)
        rng = np.random.default_rng(manifest["seed"])
        _, weights = g.arrival_hours(rng, self.start, hours, 0)
        self.rate = weights / weights[:past].sum() * manifest["tickets_requested"]
        self.wait = g.queue_delay(weights, self.start)

    def hour(self, seconds: float) -> int:
        return int(np.clip((seconds - self.start) // HOUR, 0, len(self.rate) - 1))


def skills(seed: int) -> np.ndarray:
    return np.exp(np.random.default_rng([seed, 1]).normal(0, .20, g.N_AGENTS + 1))


def plan(ticket: int, created: float, category: str, priority: str, channel: str | None,
         demand: Demand, skill: np.ndarray, complexity: float | None = None) -> dict:
    """Déroulé complet d'un ticket ; mêmes formules que `generate_history.build`."""
    rng = np.random.default_rng([42, ticket])
    c, p = g.CATEGORIES.index(category), g.PRIORITIES.index(priority)
    agent = int(rng.integers(1, g.N_AGENTS + 1))
    complexity = complexity or float(np.exp(rng.normal(0, .50)))
    effort = g.CHANNEL_EFFORT[g.CHANNELS.index(channel)] if channel in g.CHANNELS else 1.0
    hour, weekday = int(created // HOUR) % 24, (int(created // 86_400) + 3) % 7
    night = rng.uniform(0, 9) if (hour < 7 or hour >= 21) and p < 2 else 0.0
    duration = max(.08, g.BASE_HOURS[p] * g.CATEGORY_EFFORT[c] * effort * complexity * skill[agent]
                   * (1.22 if weekday >= 5 else 1.0) * float(np.exp(rng.normal(0, .42)))
                   + demand.wait[demand.hour(created)] * (.55, .38, .12)[p] + night)
    resolved = created + duration * HOUR
    reopened = resolved + rng.exponential(20) * HOUR if rng.random() < (
        .025 + .03 * (complexity > 1.6)) else None
    last = reopened + duration * HOUR * rng.uniform(.2, .8) if reopened else resolved
    ratio = duration / (48, 24, 8)[p]
    rating = int(np.clip(round(4.75 - 1.15 * min(ratio, 2.5) - .7 * bool(reopened)
                               + rng.normal(0, .8)), 1, 5))
    return {"agent": agent, "duration": duration, "taken": created + duration * HOUR * rng.uniform(.04, .45),
            "resolved": resolved, "reopened": reopened, "last": last,
            "closed": last + rng.exponential(30) * HOUR if rng.random() < .55 else None,
            "rated": last + rng.exponential(12) * HOUR if rng.random() < .38 else None, "rating": rating}


class Activity:
    def __init__(self, cnx, seed: int = 42):
        self.cnx, self.seed, self.skill = cnx, seed, skills(seed)
        self.manifest = json.loads(Path(LANDING, "manifest.json").read_text(encoding="utf-8"))

    def arrivals(self, cur, demand: Demand, since: float, now: float) -> int:
        """Nouveaux tickets : tirage de Poisson par heure, au taux de l'historique."""
        created = 0
        for h in range(demand.hour(since), demand.hour(now) + 1):
            lo = demand.start + h * HOUR
            rng = np.random.default_rng([self.seed, 7, h])
            moments = lo + np.sort(rng.random(rng.poisson(demand.rate[h]))) * HOUR
            for at in moments[(moments > since) & (moments <= now)]:
                cur.execute("SELECT nextval('support.live_id')")
                ticket = cur.fetchone()[0]
                c = int(rng.choice(6, p=g.CATEGORY_WEIGHTS))
                p = int(rng.choice(3, p=g.PRIORITY_WEIGHTS[c]))
                # Même complexité que celle du déroulé, pour que la longueur du texte en soit un indice.
                own = np.random.default_rng([42, ticket])
                own.integers(1, g.N_AGENTS + 1)
                complexity = float(np.exp(own.normal(0, .50)))
                size = int(np.clip(round(1.2 + 1.9 * complexity * np.exp(rng.normal(0, .45))), 1, 14))
                category = g.CATEGORIES[c]
                text = " ".join(g.SENTENCES[i % len(g.SENTENCES)] for i in range(size))
                owner = int(rng.integers(1000, 5000))
                cur.execute(
                    "INSERT INTO support.tickets (id, title, description, status, category, priority,"
                    " channel, owner_id, created_at, updated_at)"
                    " VALUES (%s,%s,%s,'Ouvert',%s,%s,%s,%s,%s,%s)",
                    (ticket, g.TITLES[category], f"{g.TITLES[category]}. {text}", category,
                     g.PRIORITIES[p], g.CHANNELS[int(rng.choice(4, p=g.CHANNEL_WEIGHTS))], owner,
                     stamp(at), stamp(at)))
                self.event(cur, ticket, owner, "créé", at)
                created += 1
        return created

    def event(self, cur, ticket: int, actor: int, action: str, at: float) -> None:
        cur.execute("INSERT INTO support.ticket_events (id, ticket_id, actor_id, action, created_at)"
                    " VALUES (nextval('support.live_id'), %s, %s, %s, %s)",
                    (ticket, actor, action, stamp(at)))

    def progress(self, cur, demand: Demand, now: float) -> dict[str, int]:
        """Applique aux tickets non terminés les étapes de leur déroulé déjà échues."""
        counts = {"pris en charge": 0, "résolus": 0, "rouverts": 0, "fermés": 0, "notés": 0}
        cur.execute("""
            SELECT t.id, extract(epoch FROM t.created_at)::float8, t.category, t.priority, t.channel,
                   t.status, t.assigned_to_id, t.owner_id, extract(epoch FROM t.updated_at)::float8,
                   EXISTS (SELECT 1 FROM support.ticket_events e WHERE e.ticket_id = t.id
                           AND e.action = 'rouvert par le client'),
                   EXISTS (SELECT 1 FROM support.feedbacks f WHERE f.ticket_id = t.id)
            FROM support.tickets t WHERE t.status <> 'Fermé'""")
        for (ticket, created, category, priority, channel, status, agent, owner, seen, was_reopened,
             has_rating) in cur.fetchall():
            category = (category or "").strip().capitalize()
            if category not in g.CATEGORIES or priority not in g.PRIORITIES:
                continue   # anomalie volontaire : elle reste en quarantaine
            p = plan(ticket, created, category, priority, channel, demand, self.skill)
            agent = agent or p["agent"]
            # Ticket d'une autre origine, déjà plus avancé que son déroulé : la suite part de son
            # dernier changement connu, avec une part de la durée prévue.
            rng = np.random.default_rng([self.seed, 11, ticket])
            after = lambda at: at if at > seen else seen + p["duration"] * HOUR * rng.uniform(.1, .6)
            if status == "Ouvert" and (at := after(p["taken"])) <= now:
                self.move(cur, ticket, "status='En cours', assigned_to_id=%s", at, agent)
                self.event(cur, ticket, agent, "pris en charge", at)
                counts["pris en charge"] += 1
                status, seen = "En cours", at
            if status == "En cours" and (
                    at := after(p["last"] if was_reopened else p["resolved"])) <= now:
                self.move(cur, ticket, "status='Résolu', resolved_at=%s, resolved_by_id=%s",
                          at, stamp(at), agent)
                self.event(cur, ticket, agent, "réponse envoyée (résolu)", at)
                counts["résolus"] += 1
                status, seen = "Résolu", at
            if status != "Résolu" or ticket < FIRST_LIVE_ID:
                continue   # la suite de l'historique importé (fermeture, note) n'est pas réinventée
            if p["reopened"] and not was_reopened and seen < p["reopened"] <= now:
                self.move(cur, ticket, "status='En cours', resolved_at=NULL", p["reopened"])
                self.event(cur, ticket, owner, "rouvert par le client", p["reopened"])
                counts["rouverts"] += 1
                continue
            if p["reopened"] and not was_reopened:
                continue
            if p["rated"] and not has_rating and p["rated"] <= now:
                cur.execute("INSERT INTO support.feedbacks (id, ticket_id, client_id, agent_id, rating,"
                            " created_at) VALUES (nextval('support.live_id'),%s,%s,%s,%s,%s)",
                            (ticket, owner, agent, p["rating"], stamp(max(p["rated"], seen))))
                counts["notés"] += 1
            if p["closed"] and seen < p["closed"] <= now and (has_rating or not p["rated"]
                                                              or p["rated"] <= now):
                self.move(cur, ticket, "status='Fermé', closed_at=%s", p["closed"], stamp(p["closed"]))
                self.event(cur, ticket, owner, "fermé", p["closed"])
                counts["fermés"] += 1
        return counts

    def move(self, cur, ticket: int, assignments: str, at: float, *values) -> None:
        cur.execute(f"UPDATE support.tickets SET {assignments}, updated_at=%s WHERE id=%s",
                    (*values, stamp(at), ticket))

    def catch_up(self) -> dict[str, int]:
        now = time.time()
        with self.cnx.cursor() as cur:
            cur.execute("SELECT extract(epoch FROM max(created_at))::float8 FROM support.tickets")
            since = cur.fetchone()[0] or now - 24 * HOUR
            demand = Demand(self.manifest, now)
            counts = {"créés": self.arrivals(cur, demand, since, now),
                      **self.progress(cur, demand, now)}
        self.cnx.commit()
        return {k: v for k, v in counts.items() if v}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--follow", action="store_true", help="continue après le rattrapage")
    parser.add_argument("--every", type=int, default=120, help="secondes entre deux passages")
    args = parser.parse_args()
    activity = Activity(connect("support_ops", "source_app"))
    while True:
        print(f"{datetime.now(timezone.utc):%H:%M:%S} UTC {activity.catch_up() or 'rien de nouveau'}",
              flush=True)
        if not args.follow:
            return
        time.sleep(args.every)


if __name__ == "__main__":
    main()
