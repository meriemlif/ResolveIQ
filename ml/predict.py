"""Attribue un score de risque SLA aux tickets ouverts (batch et temps réel, même code).

fact_predictions — grain : un ticket × une version de modèle. Un score déjà émis n'est
jamais réécrit : on garde ce qui a été réellement prédit.
"""
import json
from pathlib import Path

from pyspark.ml import PipelineModel
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from spark.common import DATA, exists, job_run, lake_lock, session, table
from spark.gold import publish, save
from spark.silver import upsert

CURRENT = Path(DATA, "models", "current")


def model_available() -> bool:
    return (CURRENT / "meta.json").exists()


def score(spark) -> int:
    meta = json.loads((CURRENT / "meta.json").read_text(encoding="utf-8"))
    model = PipelineModel.load(str(CURRENT / "pipeline"))
    todo = spark.read.format("delta").load(table("gold", "ml_features")).filter("is_open")
    path = table("gold", "fact_predictions")
    if exists(spark, path):
        done = spark.read.format("delta").load(path).filter(
            F.col("model_version") == meta["version"]).select("ticket_id")
        todo = todo.join(done, "ticket_id", "left_anti")
    predictions = model.transform(todo).select(
        "ticket_id", F.lit(meta["version"]).alias("model_version"),
        F.lit(meta["name"]).alias("model_name"),
        vector_to_array("probability")[1].alias("risk_score"),
        F.lit(float(meta["threshold"])).alias("threshold"),
        F.current_timestamp().alias("predicted_at")
    ).withColumn("at_risk", F.col("risk_score") >= F.col("threshold")).persist()
    count = predictions.count()
    if count:
        upsert(spark, predictions, path,
               "t.ticket_id = s.ticket_id AND t.model_version = s.model_version")
    predictions.unpersist()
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
        publish(spark, ["tickets_a_risque"])
    return count


def main() -> None:
    if not model_available():
        raise SystemExit("Aucun modèle entraîné : lancer d'abord python -m ml.train")
    with lake_lock(), job_run("ml_predict") as report:
        report["rows"] = score(session("ml-predict"))


if __name__ == "__main__":
    main()
