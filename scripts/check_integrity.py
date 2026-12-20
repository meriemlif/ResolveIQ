"""Vérifie que le flux n'a ni perdu ni dupliqué de données, de PostgreSQL à Silver.

    docker compose run --rm -e SPARK_DRIVER_MEMORY=900m -e SPARK_CORES=2 jobs python -m scripts.check_integrity

Lecture seule. Code de sortie 1 si une anomalie n'est pas expliquée.
"""
from pyspark.sql import functions as F

from spark.common import connect, session, table

# Versions plus récentes que Silver tolérées : elles sont en route dans le flux.
IN_FLIGHT = "10 minutes"


def query(sql: str, database: str = "analytics", user: str = "analytics") -> list[tuple]:
    with connect(database, user) as cnx, cnx.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def main() -> None:
    spark = session("integrite")
    spark.sparkContext.setLogLevel("ERROR")
    read = lambda layer, name: spark.read.format("delta").load(table(layer, name))
    problems = []

    def verdict(label: str, bad: int, detail: str = "") -> None:
        print(f"{'OK    ' if not bad else 'ECHEC '} {label} : {bad}" + (f" ({detail})" if detail else ""), flush=True)
        if bad:
            problems.append(label)

    batches = query("SELECT count(*), count(DISTINCT batch_id), min(batch_id), max(batch_id) "
                    "FROM monitoring.stream_batches")[0]
    # Un lot coupé par un arrêt est rejoué : c'est normal, à condition de ne rien dupliquer (contrôlé ensuite).
    print(f"INFO   micro-lots {batches[2]} à {batches[3]}, dont {batches[0] - batches[1]} rejoué(s) après un arrêt")
    verdict("micro-lots manquants", batches[3] - batches[2] + 1 - batches[1])

    bronze = read("bronze", "cdc")
    for r in (bronze.groupBy("topic", "partition").agg(
            F.count("*").alias("n"), F.countDistinct("offset").alias("d"),
            F.min("offset").alias("a"), F.max("offset").alias("b"),
            F.sum((F.get_json_object("value", "$.op") == "d").cast("int")).alias("suppressions"))
            .orderBy("topic", "partition").collect()):
        name = f"{r.topic.split('.')[-1]}/{r.partition}"
        verdict(f"messages Kafka en double dans Bronze, {name}", r.n - r.d, f"{r.n} messages")
        # Chaque suppression est suivie d'un message vide, volontairement non conservé.
        verdict(f"messages Kafka manquants dans Bronze, {name}", max(0, r.b - r.a + 1 - r.d - (r.suppressions or 0)))

    quarantine = read("silver", "quarantine").withColumn("id", F.col("record_id").cast("long"))
    for name in ("tickets", "ticket_events", "feedbacks"):
        silver = read("silver", name)
        counts = silver.agg(F.count("*").alias("n"), F.countDistinct("id").alias("d")).first()
        verdict(f"identifiants en double dans Silver, {name}", counts.n - counts.d, f"{counts.n} lignes")
        rows = query(f"SELECT id FROM support.{name} WHERE created_at < now() - interval '{IN_FLIGHT}'",
                     "support_ops", "source_app")
        source = spark.createDataFrame(rows, "id long")
        missing = source.join(silver.select("id"), "id", "left_anti")
        refused = quarantine.filter(F.col("table_name") == name).select("id").distinct()
        total = missing.count()
        unexplained = missing.join(refused, "id", "left_anti").count()
        verdict(f"lignes source absentes de Silver sans motif, {name}", unexplained,
                f"{len(rows)} lignes source, {total} en quarantaine")

    rows = query("SELECT id, status, priority, extract(epoch FROM updated_at)::float8 FROM support.tickets "
                 f"WHERE updated_at < now() - interval '{IN_FLIGHT}'", "support_ops", "source_app")
    source = spark.createDataFrame(rows, "id long, s string, p string, u double")
    late = (read("silver", "tickets").join(source, "id")
            .filter((F.col("status") != F.col("s")) | (F.col("priority") != F.col("p"))))
    refused = quarantine.filter("table_name = 'tickets'").select("id").distinct()
    verdict("tickets dont l'état diffère de la source", late.join(refused, "id", "left_anti").count(),
            f"{len(rows)} comparés")
    raise SystemExit(f"{len(problems)} anomalie(s) : {problems}" if problems else 0)


if __name__ == "__main__":
    main()
