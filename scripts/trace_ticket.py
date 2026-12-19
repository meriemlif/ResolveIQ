"""Suit un ticket de bout en bout : crée un ticket puis affiche son arrivée à chaque étape.

    python -m scripts.trace_ticket
    python -m scripts.trace_ticket --timeout 300
"""
import argparse
import time

from data_generator.simulate_stream import Simulator
from spark.common import connect, exists, session, table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--timeout", type=int, default=300)
    args = parser.parse_args()
    spark = session("trace")
    cnx = connect("support_ops", "source_app")
    with cnx.cursor() as cur:
        ticket = Simulator(cur, None).create("Paiement", "Élevée")
    cnx.commit()
    cnx.close()
    start = time.monotonic()
    print(f"[  0.0 s] PostgreSQL : ticket {ticket} créé (Paiement, Élevée)", flush=True)

    def rows(layer, name, where, *columns):
        path = table(layer, name)
        if not exists(spark, path):
            return []
        return spark.read.format("delta").load(path).filter(where).select(*columns).collect()

    def served():
        with connect() as db, db.cursor() as cur:
            cur.execute("SELECT to_regclass('serving.tickets_a_risque')")
            if cur.fetchone()[0] is None:
                return []
            cur.execute("SELECT round(risk_score::numeric, 4), at_risk, model_name "
                        "FROM serving.tickets_a_risque WHERE ticket_id = %s", (ticket,))
            return cur.fetchall()

    stages = [
        ("Bronze", lambda: rows("bronze", "cdc", "topic LIKE '%.tickets' AND "
                                f"get_json_object(value, '$.after.id') = '{ticket}'",
                                "topic", "partition", "offset")),
        ("Silver", lambda: rows("silver", "tickets", f"id = {ticket}", "status", "category", "_source")),
        ("Gold", lambda: rows("gold", "fact_tickets", f"ticket_id = {ticket}",
                              "sla_due_at", "ingestion_path")),
        ("Prédiction", lambda: rows("gold", "fact_predictions", f"ticket_id = {ticket}",
                                    "risk_score", "at_risk", "model_name")),
        ("Dashboard", served),
    ]
    for name, probe in stages:
        while not (found := probe()):
            if time.monotonic() - start > args.timeout:
                raise SystemExit(f"{name} : ticket {ticket} toujours absent après {args.timeout} s")
            time.sleep(3)
        print(f"[{time.monotonic() - start:5.1f} s] {name} : {found[0]}", flush=True)


if __name__ == "__main__":
    main()
