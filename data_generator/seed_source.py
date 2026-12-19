"""Charge dans PostgreSQL les tickets récents de l'historique.

Ils existent donc À LA FOIS dans les fichiers batch et dans le flux CDC : c'est ce
recouvrement que la réconciliation Gold doit absorber sans compter deux fois un ticket.
"""
import argparse
import io

import pandas as pd

from spark.common import LANDING, connect


def copy(cur, name: str, frame: pd.DataFrame) -> None:
    buffer = io.StringIO()
    frame.to_csv(buffer, index=False, header=False)
    buffer.seek(0)
    cur.copy_expert(f"COPY support.{name} ({', '.join(frame.columns)}) FROM STDIN WITH CSV", buffer)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tickets", type=int, default=2000)
    parser.add_argument("--force", action="store_true", help="vide d'abord la source de démo")
    args = parser.parse_args()

    with connect("support_ops", "source_app") as cnx, cnx.cursor() as cur:
        cur.execute("SELECT count(*) FROM support.tickets")
        if cur.fetchone()[0] and not args.force:
            print("Source déjà alimentée : rien à faire (--force pour recharger).")
            return
        cur.execute("TRUNCATE support.tickets, support.ticket_events, support.feedbacks, support.users")

        tickets = pd.read_parquet(f"{LANDING}/tickets.parquet").dropna(subset=["id"])
        tickets = tickets[tickets["created_at"].str.startswith("20", na=False)]
        tickets = tickets.drop_duplicates("id").sort_values("id").tail(args.tickets)
        ids = set(tickets["id"])
        copy(cur, "users", pd.read_parquet(f"{LANDING}/users.parquet"))
        copy(cur, "tickets", tickets)
        for name in ("ticket_events", "feedbacks"):
            frame = pd.read_parquet(f"{LANDING}/{name}.parquet")
            copy(cur, name, frame[frame["ticket_id"].isin(ids)])
    print(f"{len(tickets)} tickets récents chargés dans la source de démonstration.")


if __name__ == "__main__":
    main()
