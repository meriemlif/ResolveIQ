"""Chaîne décisionnelle complète SupportAI Analytics, des sources au dashboard.

Le flux continu n'est jamais exécuté ici : le DAG contrôle sa santé, en temps borné.
"""
from datetime import datetime, timedelta

from airflow.models.dag import DAG
from airflow.operators.bash import BashOperator


def step(task_id: str, module: str, minutes: int = 20, **kwargs) -> BashOperator:
    return BashOperator(
        task_id=task_id, bash_command=f"cd /app && exec /usr/local/bin/python -m {module}",
        execution_timeout=timedelta(minutes=minutes), **kwargs)


with DAG(
    dag_id="supportai_pipeline",
    description="Batch, contrôle du flux, Bronze/Silver/Gold, cube, MLlib, MLflow, prédictions, prévision, dérive",
    start_date=datetime(2026, 12, 1), schedule="0 2 * * *", catchup=False, max_active_runs=1,
    max_active_tasks=1,  # un seul traitement Spark à la fois sur une machine de 16 Go
    default_args={"owner": "supportai", "retries": 1, "retry_delay": timedelta(seconds=30)},
    tags=["bigdata", "lambda", "medaillon"], doc_md=__doc__,
) as dag:
    sources = step("verifier_sources", "orchestration.checks sources", 3)
    bronze = step("ingestion_batch_bronze", "spark.jobs.bronze_batch")
    stream = step("controler_streaming", "orchestration.checks streaming", 3)
    quality = step("controles_great_expectations", "spark.jobs.quality_batch")
    silver = step("transformation_silver", "spark.jobs.silver_batch --already-checked", 30)
    gold = step("agregation_gold", "spark.jobs.gold --stage tables", 30)
    cube = step("cube_analytique", "spark.jobs.gold --stage cube", 30)
    train = step("entrainement_mllib", "ml.train", 60)
    evaluate = step("evaluation_modele", "orchestration.checks evaluation", 3)
    registry = step("verification_mlflow", "orchestration.checks mlflow", 3)
    predict = step("predictions", "ml.predict")
    forecast = step("prevision_charge", "ml.forecast", 30)
    drift = step("surveillance_derive", "ml.drift")
    dashboard = step("actualisation_dashboard", "orchestration.checks dashboard", 3)

    sources >> [bronze, stream]
    bronze >> quality
    [quality, stream] >> silver >> gold >> cube >> train >> evaluate >> registry >> predict >> forecast >> drift >> dashboard
