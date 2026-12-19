"""Évaluation finale sur un historique RÉSERVÉ, jamais consulté pendant la mise au point.

La période de test d'origine a servi à l'audit : elle n'est plus un test indépendant. On génère donc
un second historique avec une autre graine (autres tickets, autres chocs de demande, autres
conseillers), on lui applique la même chaîne Bronze → Silver → Gold dans un lakehouse séparé, puis
on mesure une seule fois le modèle déployé et celui qu'il remplace, sur la même période récente.

Portée : indépendance vis-à-vis des réglages, pas vis-à-vis du générateur. Ces résultats ne
prédisent pas les performances sur de vraies données.

    python -m ml.holdout --avant 2
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = "/data/holdout"
SEED = 20271


def prepare() -> None:
    """Construit le lakehouse réservé sans écrire dans le monitoring ni dans serving."""
    import spark.common as common
    from pyspark.sql import functions as F

    from spark import gold
    from spark.silver import SCHEMAS, to_silver

    spark = common.session("ml-holdout-prepare")
    for name in SCHEMAS:
        raw = spark.read.parquet(f"{common.LANDING}/{name}.parquet")
        raw = raw.select([F.col(c).cast("string").alias(c) for c in SCHEMAS[name]]).withColumn(
            "_source", F.lit("batch")).withColumn("_ingested_at", F.current_timestamp())
        raw.write.format("delta").mode("overwrite").save(common.table("bronze", f"{name}_batch"))
        print(name, to_silver(raw, name, "batch", already_checked=True), flush=True)
    print("tickets Gold :", gold.build_tables(spark))


def evaluate(before: str) -> None:
    import mlflow
    from pyspark.ml import PipelineModel
    from pyspark.sql import functions as F

    from ml.evaluation import scored
    from ml.train import Report, replay_frame
    from spark.common import DATA, job_run, session

    with job_run("ml_holdout") as job:
        spark = session("ml-holdout")
        read = lambda name: spark.read.format("delta").load(f"{ROOT}/lakehouse/gold/{name}")
        current = json.loads(Path(DATA, "models/current/meta.json").read_text(encoding="utf-8"))
        old = json.loads(Path(DATA, f"models/archive-v{before}/meta.json").read_text(encoding="utf-8"))
        data = (read("ml_features").filter("label_is_final AND sla_breached IS NOT NULL")
                .filter(F.col("created_at") >= F.lit(current["test_from"]).cast("timestamp"))).persist()
        job["rows"] = data.count()
        report, results = Report(), {}
        for label, meta, folder in ((f"{old['name']} (version {before})", old, f"archive-v{before}"),
                                    (current["name"], current, "current")):
            model = PipelineModel.load(f"{DATA}/models/{folder}/pipeline")
            pred = scored(model, data).persist()
            results[label] = report.add("réserve", label, meta["version"], pred, float(meta["threshold"]),
                                        meta is current, detail=True)
            print(label, json.dumps({k: v for k, v in results[label].items()}, ensure_ascii=False,
                                    default=float), flush=True)
        report.backtest("réserve", replay_frame(pred, read("fact_tickets")), current["landmark"])
        report.publish(spark, keep_other_sets=True)
        mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
        with mlflow.start_run(run_id=current["run_id"]):
            mlflow.log_metrics({f"reserve_{k}": float(v) for k, v in results[current["name"]].items()
                                if k != "matrice"})
            mlflow.log_dict({k: v for k, v in results.items()}, "evaluation_reservee.json")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--avant", required=True, help="version archivée à comparer")
    parser.add_argument("--prepare", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.prepare:
        return prepare()
    if not Path(ROOT, "lakehouse/gold/ml_features").exists():
        manifest = json.loads(Path("/data/landing/manifest.json").read_text(encoding="utf-8"))
        shutil.rmtree(ROOT, ignore_errors=True)
        subprocess.run([sys.executable, "-m", "data_generator.generate_history", "--profile", "dev",
                        "--seed", str(SEED), "--as-of", manifest["as_of"], "--out", f"{ROOT}/landing"],
                       check=True)
        # Processus séparé : DATA_DIR est lu à l'import, rien ne peut donc viser le lac principal.
        subprocess.run([sys.executable, "-m", "ml.holdout", "--avant", args.avant, "--prepare"],
                       check=True, env={**os.environ, "DATA_DIR": ROOT})
    evaluate(args.avant)


if __name__ == "__main__":
    main()
