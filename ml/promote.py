"""Mise en service d'un modèle candidat. Décision humaine : jamais appelée par le DAG.

    python -m ml.promote

L'ancien modèle est conservé dans models/archive-vN. Les tickets ouverts sont ensuite évalués par la
nouvelle version ; les scores déjà émis restent dans fact_predictions. Les mesures sur le jeu réservé
concernent l'ancienne version : relancer `python -m ml.holdout --avant N`.
"""
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

import mlflow
from pyspark.ml import PipelineModel
from pyspark.sql import functions as F


def promote(spark) -> str:
    from ml.explain import publish_document
    from ml.train import CANDIDATE, EXPLAINABLE, MODEL_DIR, REGISTRY, labelled, window
    from spark.gold import publish, save

    if not (CANDIDATE / "meta.json").exists():
        raise SystemExit("Aucun candidat : lancer d'abord python -m ml.train")
    meta = json.loads((CANDIDATE / "meta.json").read_text(encoding="utf-8"))
    names = sorted(p.name for p in (CANDIDATE / "tables").iterdir())
    for name in names:
        save(spark.read.parquet(str(CANDIDATE / "tables" / name)), name)
    current = Path(MODEL_DIR, "current")
    if current.exists():
        old = json.loads((current / "meta.json").read_text(encoding="utf-8"))["version"]
        archive = Path(MODEL_DIR, f"archive-v{old}")
        shutil.rmtree(archive, ignore_errors=True)
        current.rename(archive)
    CANDIDATE.rename(current)
    save(spark.createDataFrame([(json.dumps(meta, ensure_ascii=False),)], "parametres string"), "ml_parametres")
    publish(spark, [*names, "ml_parametres"])
    if meta["name"] in EXPLAINABLE:
        data = labelled(spark)
        train = window(data, None, datetime.fromisoformat(meta["test_from"]).timestamp()).persist()
        publish_document(spark, PipelineModel.load(str(current / "pipeline")), meta, train,
                         data.orderBy(F.col("created_at").desc()).limit(5000))
    mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    mlflow.MlflowClient().set_registered_model_alias(REGISTRY, "champion", meta["version"])
    print(f"Version {meta['version']} en service : {meta['name']}, seuil {meta['threshold']}")
    return meta["version"]


def main() -> None:
    from ml.predict import score
    from spark.common import job_run, lake_lock, session

    with job_run("ml_promote") as job, lake_lock():
        spark = session("ml-promote")
        promote(spark)
        job["rows"] = score(spark)


if __name__ == "__main__":
    main()
