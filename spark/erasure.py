"""Droit à l'effacement : registre des demandes et suppression dans toutes les couches.

Supprimer les lignes ne suffit pas : l'export historique et Kafka peuvent être relus. Un registre garde
donc le pseudonyme du client et de ses tickets (jamais leur identifiant) et filtre les relectures :
- fichiers : la ligne n'entre plus dans Bronze ;
- Kafka : le message est vidé, mais sa position reste, donc la continuité des offsets se contrôle toujours.
"""
import os

from pyspark.sql import DataFrame
from pyspark.sql import functions as F

from spark.common import exists, table

OWNER = {"tickets": "owner_id"}
TICKET = {"tickets": "id", "ticket_events": "ticket_id", "feedbacks": "ticket_id"}


def pseudonym(column, prefix: str = ""):
    column = F.col(column) if isinstance(column, str) else column
    return F.when(column.isNotNull(), F.sha2(F.concat(
        F.lit(f"{os.environ['PSEUDONYM_KEY']}|{prefix}"), column.cast("string")), 256))


def ticket_key(column):
    return pseudonym(column, "ticket|")


def _register(spark):
    path = table("silver", "effacements")
    return spark.read.format("delta").load(path) if exists(spark, path) else None


def _erased(df: DataFrame, register: DataFrame, ticket, owner=None, created=None) -> DataFrame:
    """Ajoute _efface : ticket déjà effacé, ou ticket d'un client effacé créé avant sa demande."""
    tickets = register.filter("nature = 'ticket'").select(F.col("cle").alias("_t")).distinct()
    df = df.withColumn("_k", ticket_key(ticket)).join(F.broadcast(tickets), F.col("_k") == F.col("_t"), "left")
    found = F.col("_t").isNotNull()
    if owner is not None:
        clients = (register.filter("nature = 'client'").groupBy(F.col("cle").alias("_c"))
                   .agg(F.max("demande_le").alias("_d")))
        when = F.expr(f"try_cast({created} AS timestamp)")
        df = df.withColumn("_o", pseudonym(owner)).join(F.broadcast(clients), F.col("_o") == F.col("_c"), "left")
        found = found | (F.col("_c").isNotNull() & (when.isNull() | (when <= F.col("_d"))))
    return df.withColumn("_efface", found).drop("_k", "_t", "_o", "_c", "_d")


def without_erased(df: DataFrame, name: str) -> DataFrame:
    """Chemin batch : retire d'un export les lignes des personnes effacées."""
    register = _register(df.sparkSession)
    if register is None:
        return df
    owner = OWNER.get(name)
    return (_erased(df, register, TICKET[name], owner, "created_at" if owner else None)
            .filter("NOT _efface").drop("_efface"))


def _field(*paths: str):
    return F.coalesce(*[F.get_json_object("value", f"$.{side}.{p}") for p in paths for side in ("after", "before")])


def message_ticket():
    """Ticket concerné par un message Debezium, quelle que soit sa table."""
    return F.when(F.col("topic").endswith(".tickets"), _field("id")).otherwise(_field("ticket_id"))


def mask_messages(batch: DataFrame) -> DataFrame:
    """Chemin temps réel : vide les messages des personnes effacées, sans perdre leur position."""
    register = _register(batch.sparkSession)
    if register is None:
        return batch.withColumn("_erased_at", F.lit(None).cast("timestamp"))
    columns = batch.columns
    df = (batch.withColumn("_ticket", message_ticket()).withColumn("_owner", _field("owner_id"))
          .withColumn("_created", _field("created_at")))
    df = _erased(df, register, "_ticket", "_owner", "_created")
    empty = {"key", "value"}
    return df.select(*[F.when(~F.col("_efface"), F.col(c)).alias(c) if c in empty else F.col(c) for c in columns],
                     F.when(F.col("_efface"), F.current_timestamp()).alias("_erased_at"))
