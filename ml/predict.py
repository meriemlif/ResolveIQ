"""Attribue un score de risque SLA aux tickets ouverts (batch et temps réel, même code).

fact_predictions — grain : un ticket × une version de modèle. Un score déjà émis n'est
jamais réécrit : on garde ce qui a été réellement prédit.
"""
import json
from functools import lru_cache
from pathlib import Path

from delta.tables import DeltaTable
from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from ml.explain import INPUTS
from spark.common import DATA, exists, job_run, lake_lock, session, table
from spark.gold import publish, save
from spark.silver import upsert

CURRENT = Path(DATA, "models", "current")


@lru_cache(maxsize=1)
def _pipeline(spark, version: str, metadata: bytes):
    """Une seule version par session, invalidée à la promotion ou au retour arrière."""
    return PipelineModel.load(str(CURRENT / "pipeline"))


def model_available() -> bool:
    return (CURRENT / "meta.json").exists()


def with_features(spark, path: str, model, version: str) -> None:
    """Ajoute à une table existante la colonne des variables lues (migration, une seule fois).

    Pour les scores déjà émis, les variables recalculées ne sont retenues que si elles redonnent
    exactement le même score ; sinon la colonne reste vide et l'explication est dite indisponible.
    """
    if "features" in spark.read.format("delta").load(path).columns:
        return
    spark.sql(f"ALTER TABLE delta.`{path}` ADD COLUMNS (features STRING)")
    again = model.transform(spark.read.format("delta").load(table("gold", "ml_features"))
                            .filter("is_open")).select(
        "ticket_id", vector_to_array("probability")[1].alias("again"),
        F.to_json(F.struct(*INPUTS)).alias("features"))
    (DeltaTable.forPath(spark, path).alias("t").merge(
        again.alias("s"), f"t.ticket_id = s.ticket_id AND t.model_version = '{version}' "
                          "AND abs(t.risk_score - s.again) < 1e-9")
     .whenMatchedUpdate(set={"features": "s.features"}).execute())


def score(spark) -> int:
    metadata = (CURRENT / "meta.json").read_bytes()
    meta = json.loads(metadata)
    model = _pipeline(spark, meta["version"], metadata)
    todo = spark.read.format("delta").load(table("gold", "ml_features")).filter("is_open")
    path = table("gold", "fact_predictions")
    if exists(spark, path):
        with_features(spark, path, model, meta["version"])
        done = spark.read.format("delta").load(path).filter(
            F.col("model_version") == meta["version"]).select("ticket_id")
        todo = todo.join(done, "ticket_id", "left_anti")
    predictions = model.transform(todo).select(
        "ticket_id", F.lit(meta["version"]).alias("model_version"),
        F.lit(meta["name"]).alias("model_name"),
        vector_to_array("probability")[1].alias("risk_score"),
        F.lit(float(meta["threshold"])).alias("threshold"),
        F.current_timestamp().alias("predicted_at"),
        F.to_json(F.struct(*INPUTS)).alias("features")
    ).withColumn("at_risk", F.col("risk_score") >= F.col("threshold")).persist()
    try:
        count = predictions.count()
        if count:
            upsert(spark, predictions, path,
                   "t.ticket_id = s.ticket_id AND t.model_version = s.model_version")
    finally:
        predictions.unpersist(blocking=True)
    if exists(spark, path):
        # Vue de travail du responsable : tickets encore ouverts, score de la version active.
        (spark.read.format("delta").load(path).filter(F.col("model_version") == meta["version"])
         .createOrReplaceTempView("predictions_actives"))
        (spark.read.format("delta").load(table("gold", "fact_tickets"))
         .createOrReplaceTempView("facts_for_risk"))
        save(spark.sql("""
            SELECT f.ticket_id, f.category, f.initial_priority AS priority, f.status, f.channel,
                   f.agent_id, f.created_at, f.sla_due_at,
                   (unix_timestamp(f.sla_due_at) - unix_timestamp(current_timestamp())) / 3600.0
                       AS heures_restantes,
                   f.sla_breached = 1 AS deja_depasse, p.risk_score, p.threshold, p.at_risk,
                   p.model_version, p.model_name, p.predicted_at, f.ingestion_path
            FROM facts_for_risk f JOIN predictions_actives p ON p.ticket_id = f.ticket_id
            WHERE f.is_open
        """), "tickets_a_risque")
        # File complète pour ResolveIQ : tous les tickets ouverts, même sans score. Le temps restant
        # et l'urgence n'y figurent pas : l'API les calcule à l'instant de la lecture.
        save(spark.sql("""
            SELECT f.ticket_id, f.category, f.initial_priority, f.current_priority, f.status, f.channel,
                   f.agent_id, f.created_at, f.first_taken_at, f.updated_at, f.sla_hours, f.sla_due_at,
                   f.first_resolved_at, f.sla_breached, f.reopen_count, f.ingestion_path,
                   p.risk_score, p.threshold, p.model_version, p.model_name, p.predicted_at, p.features
            FROM facts_for_risk f LEFT JOIN predictions_actives p ON p.ticket_id = f.ticket_id
            WHERE f.is_open
        """), "tickets_ouverts")
        (spark.read.format("delta").load(table("silver", "ticket_events"))
         .createOrReplaceTempView("events_for_open"))
        save(spark.sql("""
            SELECT e.id AS event_id, e.ticket_id, e.action, e.created_at, e._source AS source
            FROM events_for_open e JOIN facts_for_risk f ON f.ticket_id = e.ticket_id
            WHERE f.is_open
        """), "evenements_ouverts")
        publish(spark, ["tickets_a_risque", "tickets_ouverts", "evenements_ouverts"])
    return count


def main() -> None:
    if not model_available():
        raise SystemExit("Aucun modèle entraîné : lancer d'abord python -m ml.train")
    with lake_lock(), job_run("ml_predict") as report:
        report["rows"] = score(session("ml-predict"))


if __name__ == "__main__":
    main()
