"""Transformation Bronze → Silver, UNIQUE pour le chemin batch et le chemin temps réel.

Les deux chemins fournissent les mêmes colonnes brutes en texte ; tout le reste (typage,
contrôles, quarantaine, déduplication, pseudonymisation, MERGE) n'est écrit qu'ici.
"""
from delta.tables import DeltaTable
from pyspark.sql import DataFrame, Window
from pyspark.sql import functions as F

from quality.rules import rules
from quality.validate import run_suite
from spark.common import conf, exists, table
from spark.erasure import pseudonym

SCHEMAS = {
    "tickets": {
        "id": "bigint", "title": "string", "description": "string", "status": "string",
        "category": "string", "priority": "string", "channel": "string", "owner_id": "bigint",
        "assigned_to_id": "bigint", "resolved_by_id": "bigint", "created_at": "timestamp",
        "resolved_at": "timestamp", "closed_at": "timestamp", "updated_at": "timestamp"},
    "ticket_events": {
        "id": "bigint", "ticket_id": "bigint", "actor_id": "bigint", "action": "string",
        "detail": "string", "created_at": "timestamp"},
    "feedbacks": {
        "id": "bigint", "ticket_id": "bigint", "client_id": "bigint", "agent_id": "bigint",
        "rating": "int", "created_at": "timestamp"},
}
META = ["_source", "_ingested_at"]


CLIENTS, FREE_TEXT = {"owner_id", "client_id", "actor_id"}, {"title", "description", "detail"}


def masked_raw(name: str):
    """Contenu rejeté sans identifiant client ni texte libre. L'original reste dans Bronze.

    Rejouable : un contenu déjà masqué est laissé tel quel.
    """
    row = F.from_json("_raw", ", ".join(f"{c} string" for c in SCHEMAS[name]))
    fields = []
    for column in SCHEMAS[name]:
        value = row[column]
        if column in CLIENTS:
            value = F.when(F.length(value) == 64, value).otherwise(pseudonym(value))
        elif column in FREE_TEXT:
            value = F.when(value.rlike(r"^\[\d+ caractères\]$"), value).when(
                value.isNotNull(), F.format_string("[%d caractères]", F.length(value)))
        fields.append(value.alias(column))
    return F.to_json(F.struct(*fields))


def mask_quarantine(spark) -> None:
    """Applique le masquage aux lignes mises en quarantaine avant qu'il n'existe."""
    path = table("silver", "quarantine")
    if exists(spark, path):
        for name in SCHEMAS:
            DeltaTable.forPath(spark, path).update(
                (F.col("table_name") == name) & (F.col("_raw") != masked_raw(name)), {"_raw": masked_raw(name)})


def typed(raw: DataFrame, name: str) -> DataFrame:
    """Typage tolérant : une valeur illisible devient NULL, donc visible par les contrôles."""
    df = raw.select(
        *[F.expr(f"try_cast({c} AS {t})").alias(c) for c, t in SCHEMAS[name].items()],
        *META, F.to_json(F.struct(*SCHEMAS[name])).alias("_raw"))
    if name == "tickets":
        df = (df.withColumn("category", F.initcap(F.trim("category")))
              .withColumn("channel", F.lower(F.trim("channel")))
              .withColumn("resolution_hours",
                          (F.col("resolved_at").cast("double")
                           - F.col("created_at").cast("double")) / 3600))
    return df


def cleaned(df: DataFrame, name: str) -> DataFrame:
    """Colonnes métier conservées : le texte libre et les identifiants clients n'y entrent pas."""
    if name == "tickets":
        return df.select(
            "id", "status", "category", "priority",
            F.when(F.col("channel").isin(conf()["channels"]), F.col("channel"))
            .otherwise("inconnu").alias("channel"),
            pseudonym("owner_id").alias("client_key"),
            F.col("assigned_to_id").alias("agent_id"), "resolved_by_id",
            F.coalesce(F.length("description"), F.lit(0)).alias("description_length"),
            F.col("description").isNull().alias("description_missing"),
            "created_at", "resolved_at", "closed_at", "updated_at", *META)
    if name == "ticket_events":
        # Le détail n'est gardé que pour les changements de priorité (pas de texte libre).
        return df.select(
            "id", "ticket_id", "action",
            F.when(F.col("action") == "priorité modifiée", F.col("detail")).alias("detail"),
            "created_at", *META)
    return df.select("id", "ticket_id", pseudonym("client_id").alias("client_key"), "agent_id",
                     "rating", "created_at", *META)


def to_silver(raw: DataFrame, name: str, source: str, html: bool = True,
              already_checked: bool = False) -> dict:
    """Contrôle, met en quarantaine puis fusionne un lot. Rejouable sans effet de bord."""
    spark = raw.sparkSession
    df = typed(raw, name).persist()
    try:
        total = df.count()
        if total == 0:
            return {"received": 0, "rejected": 0, "duplicates": 0, "merged": 0}
        if not already_checked:
            run_suite(df.drop("_raw", *META), name, source, html)

        blocking = [r for r in rules(name) if r.blocking and r.valid_sql]
        reasons = F.filter(F.array(*[F.when(~F.expr(r.valid_sql), F.lit(r.name))
                                     for r in blocking]), lambda reason: reason.isNotNull())
        flagged = df.withColumn("_reasons", reasons)
        rejected = flagged.filter(F.size("_reasons") > 0).select(
            F.lit(name).alias("table_name"), F.col("id").cast("string").alias("record_id"),
            "_reasons", "_raw", *META, F.sha2(F.concat_ws("|", "_source", "_raw"), 256)
            .alias("reject_key")).dropDuplicates(["reject_key"]).withColumn("_raw", masked_raw(name))
        n_rejected = flagged.filter(F.size("_reasons") > 0).count()
        if n_rejected:
            upsert(spark, rejected, table("silver", "quarantine"), "t.reject_key = s.reject_key")

        # Dernière version de chaque enregistrement du lot ; les copies exactes disparaissent.
        version = "updated_at" if name == "tickets" else "created_at"
        rank = Window.partitionBy("id").orderBy(F.col(version).desc(), F.col("_ingested_at").desc())
        valid = flagged.filter(F.size("_reasons") == 0)
        latest = (cleaned(valid.withColumn("_rank", F.row_number().over(rank))
                          .filter("_rank = 1"), name))
        n_valid = total - n_rejected
        merged = latest.count()
        # Un événement tardif plus ancien que la version connue est ignoré.
        newer = "s.updated_at > t.updated_at" if name == "tickets" else "s.created_at > t.created_at"
        upsert(spark, latest, table("silver", name), "t.id = s.id", newer)
        return {"received": total, "rejected": n_rejected, "duplicates": n_valid - merged,
                "merged": merged}
    finally:
        df.unpersist()


def upsert(spark, df: DataFrame, path: str, key: str, update_when: str | None = None) -> None:
    if not exists(spark, path):
        df.write.format("delta").mode("append").save(path)
        return
    merge = DeltaTable.forPath(spark, path).alias("t").merge(df.alias("s"), key)
    if update_when:
        merge = merge.whenMatchedUpdateAll(condition=update_when)
    merge.whenNotMatchedInsertAll().execute()


def forget(spark, ids: DataFrame, name: str) -> None:
    """Propage une suppression à la source (droit à l'effacement) vers Silver."""
    path = table("silver", name)
    if exists(spark, path):
        (DeltaTable.forPath(spark, path).alias("t").merge(ids.alias("s"), "t.id = s.id")
         .whenMatchedDelete().execute())
