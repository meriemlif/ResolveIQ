"""Entraîne et évalue les modèles Spark MLlib de risque SLA, avec suivi MLflow.

Découpage TEMPOREL : on apprend sur le passé et on teste sur la période la plus récente.
Le seuil de décision et le choix du modèle se font sur la validation ; le test ne sert
qu'à la mesure finale.
"""
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import mlflow
from pyspark.ml import Pipeline
from pyspark.ml.classification import LogisticRegression, RandomForestClassifier
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.feature import (OneHotEncoder, SQLTransformer, StandardScaler, StringIndexer,
                                VectorAssembler)
from pyspark.ml.functions import vector_to_array
from pyspark.sql import functions as F

from spark.common import DATA, conf, job_run, session, table
from spark.gold import publish, save

CATEGORICAL = ["category", "initial_priority", "channel"]
CYCLIC = ["hour", "weekday"]
NUMERIC = ["is_weekend", "description_missing", "log_description", "open_tickets", "arrivals_24h",
           "net_load_24h", "recent_breach_rate"]
MODEL_DIR = f"{DATA}/models"


def pipeline(classifier) -> Pipeline:
    return Pipeline(stages=[
        SQLTransformer(statement="SELECT *, log1p(description_length) AS log_description FROM __THIS__"),
        StringIndexer(inputCols=CATEGORICAL, outputCols=[f"{c}_idx" for c in CATEGORICAL],
                      handleInvalid="keep"),
        OneHotEncoder(inputCols=[f"{c}_idx" for c in CATEGORICAL] + CYCLIC,
                      outputCols=[f"{c}_vec" for c in CATEGORICAL + CYCLIC], handleInvalid="keep"),
        VectorAssembler(inputCols=NUMERIC, outputCol="numeric_raw"),
        StandardScaler(inputCol="numeric_raw", outputCol="numeric_vec", withMean=True),
        VectorAssembler(inputCols=[f"{c}_vec" for c in CATEGORICAL + CYCLIC] + ["numeric_vec"],
                        outputCol="features"),
        classifier,
    ])


def temporal_split(df):
    c = conf()["ml"]
    bounds = [c["train_fraction"], c["train_fraction"] + c["validation_fraction"]]
    stamped = df.withColumn("_t", F.unix_timestamp("created_at").cast("double"))
    t1, t2 = stamped.approxQuantile("_t", bounds, 0.001)
    due = F.unix_timestamp("sla_due_at")
    # Embargo : un ticket dont le verdict tombe après la frontière n'est pas appris.
    return (stamped.filter((F.col("_t") < t1) & (due <= t1)),
            stamped.filter((F.col("_t") >= t1) & (F.col("_t") < t2) & (due <= t2)),
            stamped.filter(F.col("_t") >= t2), t1, t2)


def scored(model, df):
    return model.transform(df).select(
        F.col("sla_breached").cast("double").alias("label"),
        vector_to_array("probability")[1].alias("score")).persist()


def confusion(pred, threshold: float) -> dict:
    flag, label = F.col("score") >= threshold, F.col("label") == 1
    row = pred.select(F.count_if(flag & label).alias("tp"), F.count_if(flag & ~label).alias("fp"),
                      F.count_if(~flag & label).alias("fn"),
                      F.count_if(~flag & ~label).alias("tn")).first()
    return row.asDict()


def from_confusion(c: dict) -> dict:
    tp, fp, fn, tn = c["tp"], c["fp"], c["fn"], c["tn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"accuracy": (tp + tn) / max(1, tp + fp + fn + tn), "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def areas(pred) -> dict:
    ev = BinaryClassificationEvaluator(rawPredictionCol="score", labelCol="label")
    return {"roc_auc": ev.evaluate(pred, {ev.metricName: "areaUnderROC"}),
            "pr_auc": ev.evaluate(pred, {ev.metricName: "areaUnderPR"})}


def best_threshold(pred) -> float:
    grid = [round(.05 * i, 2) for i in range(2, 17)]
    return max(grid, key=lambda t: from_confusion(confusion(pred, t))["f1"])


def rule_baseline(train, df):
    """Référence simple : taux de dépassement historique par priorité et catégorie."""
    rates = train.groupBy("category", "initial_priority").agg(
        F.avg("sla_breached").alias("score"))
    overall = train.agg(F.avg("sla_breached")).first()[0]
    return (df.join(F.broadcast(rates), ["category", "initial_priority"], "left")
            .select(F.col("sla_breached").cast("double").alias("label"),
                    F.coalesce("score", F.lit(overall)).alias("score")).persist())


def importances(model, sample) -> list[tuple[str, float]]:
    attrs = model.transform(sample.limit(1)).schema["features"].metadata["ml_attr"]["attrs"]
    names = {a["idx"]: a["name"] for group in attrs.values() for a in group}
    last = model.stages[-1]
    weights = (last.featureImportances if hasattr(last, "featureImportances")
               else last.coefficients).toArray()
    label = {f"numeric_vec_{i}": n for i, n in enumerate(NUMERIC)}
    ranked = sorted(((label.get(names.get(i, ""), names.get(i, str(i))), float(w))
                     for i, w in enumerate(weights)), key=lambda x: -abs(x[1]))
    return ranked[:20]


def main() -> None:
    with job_run("ml_train") as report:
        spark = session("ml-train")
        data = (spark.read.format("delta").load(table("gold", "ml_features"))
                .filter("label_is_final AND sla_breached IS NOT NULL"))
        train, valid, test, t1, t2 = temporal_split(data)
        train, valid, test = train.persist(), valid.persist(), test.persist()
        sizes = {"train": train.count(), "validation": valid.count(), "test": test.count()}
        if min(sizes.values()) < 30:
            raise ValueError(f"Volume insuffisant pour un découpage temporel : {sizes}")
        report["rows"] = sum(sizes.values())
        breach = {n: d.agg(F.avg("sla_breached")).first()[0]
                  for n, d in (("train", train), ("validation", valid), ("test", test))}
        print("Tailles :", sizes, "Taux de dépassement :", breach)

        mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
        mlflow.set_experiment("supportai-risque-sla")
        common = {"seed": 42, "split": "temporel", "embargo": "échéance avant la frontière",
                  "validation_from": datetime.fromtimestamp(t1, timezone.utc).isoformat(),
                  "test_from": datetime.fromtimestamp(t2, timezone.utc).isoformat(),
                  **{f"rows_{k}": v for k, v in sizes.items()}}
        candidates = {
            "Référence majoritaire": None,
            "Référence par règle": None,
            "Régression logistique": LogisticRegression(
                labelCol="sla_breached", maxIter=60, regParam=.001, elasticNetParam=0.0),
            "Random Forest": RandomForestClassifier(
                labelCol="sla_breached", numTrees=60, maxDepth=9, minInstancesPerNode=20,
                subsamplingRate=.7, seed=42),
        }
        metrics_rows, confusion_rows, fitted = [], [], {}
        for name, classifier in candidates.items():
            with mlflow.start_run(run_name=name) as run:
                if classifier is not None:
                    model = pipeline(classifier).fit(train)
                    on_valid, on_test = scored(model, valid), scored(model, test)
                    mlflow.log_params({p.name: v for p, v in classifier.extractParamMap().items()
                                       if isinstance(v, (int, float, str, bool))})
                elif name == "Référence majoritaire":
                    on_valid, on_test = [d.select(F.col("sla_breached").cast("double").alias("label"),
                                                  F.lit(0.0).alias("score")).persist()
                                         for d in (valid, test)]
                else:
                    on_valid, on_test = rule_baseline(train, valid), rule_baseline(train, test)
                threshold = .5 if name == "Référence majoritaire" else best_threshold(on_valid)
                valid_scores = {**from_confusion(confusion(on_valid, threshold)), **areas(on_valid)}
                matrix = confusion(on_test, threshold)
                result = {**from_confusion(matrix), **areas(on_test)}
                mlflow.log_params({**common, "modele": name, "seuil": threshold})
                mlflow.log_metrics({f"test_{k}": v for k, v in result.items()})
                mlflow.log_metrics({f"validation_{k}": v for k, v in valid_scores.items()})
                mlflow.log_dict(matrix, "matrice_confusion_test.json")
                if classifier is not None:
                    ranked = importances(model, train)
                    mlflow.log_dict(dict(ranked), "variables_importantes.json")
                    fitted[name] = (model, threshold, valid_scores["pr_auc"], run.info.run_id, ranked)
                metrics_rows.append((name, threshold, *[float(result[k]) for k in (
                    "accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc")],
                    float(valid_scores["pr_auc"]), run.info.run_id))
                confusion_rows.append((name, *[int(matrix[k]) for k in ("tn", "fp", "fn", "tp")]))
                print(f"{name:24s} seuil={threshold:.2f} "
                      + " ".join(f"{k}={v:.4f}" for k, v in result.items()) + f" {matrix}")

        # Choix sur la validation uniquement.
        chosen = max(fitted, key=lambda n: fitted[n][2])
        model, threshold, _, run_id, ranked = fitted[chosen]
        staging, current = Path(MODEL_DIR, "staging"), Path(MODEL_DIR, "current")
        shutil.rmtree(staging, ignore_errors=True)
        model.write().overwrite().save(str(staging / "pipeline"))
        with mlflow.start_run(run_id=run_id):
            mlflow.log_artifacts(str(staging / "pipeline"), "spark_model")
            mlflow.set_tag("retenu", "oui")
        client = mlflow.MlflowClient()
        try:
            client.create_registered_model("supportai-risque-sla")
        except mlflow.exceptions.MlflowException:
            pass  # déjà créé par un entraînement précédent
        version = client.create_model_version(
            "supportai-risque-sla", f"runs:/{run_id}/spark_model", run_id)
        client.set_registered_model_alias("supportai-risque-sla", "champion", version.version)
        (staging / "meta.json").write_text(json.dumps({
            "name": chosen, "version": str(version.version), "threshold": threshold,
            "run_id": run_id, "trained_at": datetime.now(timezone.utc).isoformat()},
            ensure_ascii=False), encoding="utf-8")
        shutil.rmtree(current, ignore_errors=True)
        staging.rename(current)
        print(f"Modèle retenu : {chosen} (version {version.version}, seuil {threshold})")

        now = datetime.now(timezone.utc)
        save(spark.createDataFrame(
            [(*r, r[0] == chosen, now) for r in metrics_rows],
            "modele string, seuil double, accuracy double, precision double, recall double, "
            "f1 double, roc_auc double, pr_auc double, pr_auc_validation double, run_id string, "
            "retenu boolean, calcule_le timestamp"), "ml_metrics")
        save(spark.createDataFrame(confusion_rows, "modele string, vrais_negatifs long, "
             "faux_positifs long, faux_negatifs long, vrais_positifs long"), "ml_confusion")
        save(spark.createDataFrame([(n, w, chosen) for n, w in ranked],
                                   "variable string, poids double, modele string"), "ml_importance")
        save(spark.createDataFrame(
            [(k, sizes[k], float(breach[k])) for k in sizes],
            "jeu string, lignes long, taux_depassement double"), "ml_datasets")
        publish(spark, ["ml_metrics", "ml_confusion", "ml_importance", "ml_datasets"])


if __name__ == "__main__":
    main()
