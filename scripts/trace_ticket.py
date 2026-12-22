"""Chronomètre un ticket synthétique sans lancer une deuxième JVM.

    python -m scripts.trace_ticket --timeout 600

Les commits Delta datent la première écriture du ticket pendant la mesure.
La dernière sonde vérifie la table lue par l'API. Mesurer React séparément.
"""
import argparse
import json
import time
from contextlib import closing
from pathlib import Path
from datetime import timezone

import pyarrow.parquet as pq

from data_generator.simulate_stream import Simulator
from spark.common import connect, table


def commits(path):
    return sorted(p for p in (path / "_delta_log").glob("*.json")
                  if len(p.stem) == 20 and p.stem.isdigit())


def find_ticket(log, ticket, key):
    """Sonde de première écriture, et non reconstruction de l'état actuel de Delta."""
    actions = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    timestamp = next(a["commitInfo"]["timestamp"] for a in actions if "commitInfo" in a)
    for action in actions:
        add = action.get("add")
        if not add or not add.get("dataChange", True):
            continue
        with pq.ParquetFile(log.parent.parent / add["path"]) as parquet:
            if key != "value":
                for batch in parquet.iter_batches(columns=[key], batch_size=8192):
                    if ticket in batch.column(0).to_pylist():
                        return timestamp / 1000, []
                continue
            for row in parquet.read(columns=["topic", "value", "partition", "offset",
                                             "kafka_timestamp", "_ingested_at"]).to_pylist():
                if not row["topic"].endswith(".tickets") or not row["value"]:
                    continue
                value = json.loads(row["value"])
                if (value.get("after") or {}).get("id") == ticket:
                    return timestamp / 1000, [
                        ("Debezium", value["ts_ms"] / 1000),
                        (f"Kafka p{row['partition']} offset {row['offset']}", row["kafka_timestamp"].replace(tzinfo=timezone.utc).timestamp()),
                        ("Début Spark", row["_ingested_at"].replace(tzinfo=timezone.utc).timestamp()),
                    ]
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    stages = [
        ("Bronze", Path(table("bronze", "cdc")), "value"),
        ("Silver", Path(table("silver", "tickets")), "id"),
        ("Gold", Path(table("gold", "fact_tickets")), "ticket_id"),
        ("Prédiction", Path(table("gold", "fact_predictions")), "ticket_id"),
    ]
    seen = {name: set(commits(path)) for name, path, _ in stages}
    with closing(connect("support_ops", "source_app")) as db, db, db.cursor() as cur:
        ticket = Simulator(cur, None).create("Paiement", "Élevée")
        cur.execute("SELECT extract(epoch FROM created_at) FROM support.tickets WHERE id = %s", (ticket,))
        start = float(cur.fetchone()[0])
    print(f"[  0.000 s] PostgreSQL : ticket {ticket} créé (Paiement, Élevée)", flush=True)
    deadline = time.monotonic() + args.timeout

    def report(name, stamp):
        print(f"[{stamp - start:7.3f} s] {name}", flush=True)

    with closing(connect()) as db:
        # Ne jamais conserver un verrou de lecture entre deux sondes de publication.
        db.autocommit = True
        published = False
        while time.monotonic() < deadline:
            if not published:
                with db.cursor() as cur:
                    cur.execute("SELECT to_regclass('serving.tickets_ouverts')")
                    if cur.fetchone()[0]:
                        cur.execute("SELECT risk_score, model_version, extract(epoch FROM clock_timestamp()) "
                                    "FROM serving.tickets_ouverts WHERE ticket_id=%s AND risk_score IS NOT NULL",
                                    (ticket,))
                        row = cur.fetchone()
                        if row:
                            report(f"PostgreSQL visible, risque {row[0]:.2%}, version {row[1]}", float(row[2]))
                            published = True
            for stage in stages.copy():
                name, path, key = stage
                for log in commits(path):
                    if log in seen[name]:
                        continue
                    found = find_ticket(log, ticket, key)
                    seen[name].add(log)
                    if found:
                        stamp, details = found
                        for label, at in details:
                            report(label, at)
                        report(f"{name} (commit {int(log.stem)})", stamp)
                        stages.remove(stage)
                        break
            if not stages and published:
                print("Vérifier l’affichage réel en filtrant le Centre d’alertes par ce numéro.")
                return
            time.sleep(1)
    missing = [s[0] for s in stages] + ([] if published else ["PostgreSQL"])
    raise SystemExit(f"Ticket {ticket}, étapes non observées : {', '.join(missing)}")


if __name__ == "__main__":
    main()
