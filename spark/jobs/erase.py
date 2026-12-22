"""Efface une personne de toutes les couches du lakehouse et des tables servies.

    python -m spark.jobs.erase --client 1234            montre ce qui serait effacé
    python -m spark.jobs.erase --client 1234 --apply    efface, puis supprime les anciens fichiers Delta

À lancer après la suppression dans l'application source, une fois le flux à jour. Les agrégats Gold sont
corrigés au recalcul suivant (spark.jobs.gold). Le VACUUM immédiat supprime aussi l'historique Delta des
tables touchées : c'est voulu, une ancienne version contiendrait encore la personne.
"""
import argparse
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.sql import functions as F

from spark import common
from spark.common import connect, exists, job_run, lake_lock, session, table
from spark.erasure import message_ticket, pseudonym, ticket_key


def tickets_of(spark, client: str) -> list[str]:
    """Tickets du client, cherchés dans Bronze : la seule couche qui garde l'identifiant d'origine."""
    found = set()
    path = table("bronze", "tickets_batch")
    if exists(spark, path):
        found |= {r[0] for r in spark.read.format("delta").load(path)
                  .filter(F.col("owner_id") == client).select("id").distinct().collect()}
    path = table("bronze", "cdc")
    if exists(spark, path):
        owner = F.coalesce(F.get_json_object("value", "$.after.owner_id"), F.get_json_object("value", "$.before.owner_id"))
        found |= {r[0] for r in spark.read.format("delta").load(path)
                  .filter(F.col("topic").endswith(".tickets") & (owner == client))
                  .select(message_ticket()).distinct().collect()}
    return sorted(found - {None})


def targets(spark, client: str, ids: list[str]) -> list[tuple[str, object]]:
    """Chaque table Delta et la condition qui désigne les lignes de la personne."""
    key = spark.range(1).select(pseudonym(F.lit(client))).first()[0]
    raw = lambda field: F.get_json_object("_raw", f"$.{field}")
    fixed = {
        "bronze.tickets_batch": (F.col("owner_id") == client) | F.col("id").isin(ids),
        "bronze.ticket_events_batch": F.col("ticket_id").isin(ids),
        "bronze.feedbacks_batch": F.col("ticket_id").isin(ids) | (F.col("client_id") == client),
        "bronze.cdc": message_ticket().isin(ids),
        "silver.quarantine": (F.col("table_name") == "tickets") & F.col("record_id").isin(ids)
        | raw("ticket_id").isin(ids) | raw("owner_id").isin(client, key) | raw("client_id").isin(client, key)}
    result = []
    for log in sorted(Path(common.LAKE).glob("*/*/_delta_log")):
        name = f"{log.parent.parent.name}.{log.parent.name}"
        columns = spark.read.format("delta").load(str(log.parent)).columns
        if name in fixed:
            result.append((name, fixed[name]))
        elif name == "silver.tickets":
            result.append((name, F.col("id").cast("string").isin(ids) | (F.col("client_key") == key)))
        elif "ticket_id" in columns:
            condition = F.col("ticket_id").cast("string").isin(ids)
            result.append((name, condition | (F.col("client_key") == key) if "client_key" in columns else condition))
    return result


def record(spark, client: str, ids: list[str]) -> None:
    keys = [("client", client)] + [("ticket", i) for i in ids]
    (spark.createDataFrame(keys, "nature string, valeur string").select(
        "nature", F.when(F.col("nature") == "client", pseudonym("valeur")).otherwise(ticket_key("valeur")).alias("cle"),
        F.current_timestamp().alias("demande_le"))
     .write.format("delta").mode("append").save(table("silver", "effacements")))


def erase(spark, client: str, apply: bool) -> dict[str, int]:
    """Renvoie le nombre de lignes de la personne, par table. Rejouable."""
    ids = tickets_of(spark, client)
    found, conditions = {}, targets(spark, client, ids)
    if apply:                         # d'abord le registre : une relecture ne peut plus rien réintroduire
        record(spark, client, ids)
        spark.conf.set("spark.databricks.delta.retentionDurationCheck.enabled", "false")
    for name, condition in conditions:
        path = table(*name.split("."))
        found[name] = spark.read.format("delta").load(path).filter(condition).count()
        if not (apply and found[name]):
            continue
        delta = DeltaTable.forPath(spark, path)
        if name == "bronze.cdc":      # la position Kafka reste, le contenu disparaît
            columns = spark.read.format("delta").load(path).columns
            if "_erased_at" not in columns:
                spark.sql(f"ALTER TABLE delta.`{path}` ADD COLUMNS (_erased_at TIMESTAMP)")
                delta = DeltaTable.forPath(spark, path)
            delta.update(condition, {"key": F.lit(None).cast("string"), "value": F.lit(None).cast("string"),
                                     "_erased_at": F.current_timestamp()})
        else:
            delta.delete(condition)
        delta.vacuum(0)
    return found


def erase_served(ids: list[str], apply: bool) -> dict[str, int]:
    """Copies PostgreSQL lues par ResolveIQ."""
    found = {}
    with connect() as cnx, cnx.cursor() as cur:
        cur.execute("SELECT table_name FROM information_schema.columns "
                    "WHERE table_schema = 'serving' AND column_name = 'ticket_id' ORDER BY 1")
        for (name,) in cur.fetchall():
            verb = "DELETE" if apply else "SELECT 1"
            cur.execute(f"{verb} FROM serving.{name} WHERE ticket_id::text = ANY(%s)", (ids,))
            found[f"serving.{name}"] = cur.rowcount
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--client", required=True, help="identifiant du client dans l'application source")
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    with lake_lock(), job_run("effacement") as report:       # le journal ne reçoit que des nombres
        spark = session("effacement")
        ids = tickets_of(spark, args.client)
        with connect("support_ops", "source_app") as cnx, cnx.cursor() as cur:
            cur.execute("SELECT count(*) FROM support.tickets WHERE owner_id::text = %s", (args.client,))
            remaining = cur.fetchone()[0]
        found = {**erase(spark, args.client, args.apply), **erase_served(ids, args.apply)}
        for name, count in found.items():
            print(f"  {name} : {count} ligne(s) {'effacée(s)' if args.apply else 'à effacer'}")
        if remaining:
            print(f"ATTENTION : {remaining} ticket(s) encore présents dans l'application source.")
        report["rows"] = sum(found.values()) if args.apply else 0


if __name__ == "__main__":
    main()
