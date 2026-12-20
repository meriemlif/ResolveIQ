"""Entraîne et évalue les modèles Spark MLlib de risque SLA, avec suivi MLflow.

Protocole : modèles, hyperparamètres et seuils sont choisis sur trois validations temporelles
successives (origine glissante), à l'intérieur des 85 % de tickets les plus anciens. Le modèle retenu
est réappris sur toute cette période puis mesuré sur les 15 % les plus récents.
L'évaluation finale indépendante se fait sur un historique réservé : python -m ml.holdout.

    python -m ml.train               entraînement complet
    python -m ml.train --explorer    grille d'hyperparamètres (validation seulement, rien n'est déployé)
"""
import argparse
import json
import os
import shutil
from datetime import datetime, timezone
from pathlib import Path

import mlflow
from pyspark.ml.classification import GBTClassifier, LogisticRegression, RandomForestClassifier
from pyspark.sql import functions as F

from decision.backtest import compare
from ml import landmark
from ml.evaluation import (areas, at_k, calibration, calibration_error, curve, rates, scored,
                           segments, thresholds)
from ml.features import BASE, ENRICHED, INITIAL, feature_names, pipeline
from spark.common import DATA, conf, job_run, session, table
from spark.gold import publish, save

MODEL_DIR = f"{DATA}/models"
REGISTRY = "supportai-risque-sla"
SIMPLE, RICH = "Régression logistique", "Régression logistique enrichie"
EXPLAINABLE = (SIMPLE, RICH)
CANDIDATE = Path(MODEL_DIR, "candidate")


def labelled(spark):
    return (spark.read.format("delta").load(table("gold", "ml_features"))
            .filter("label_is_final AND sla_breached IS NOT NULL")
            .withColumn("_t", F.unix_timestamp("created_at").cast("double"))
            .withColumn("_due", F.unix_timestamp("sla_due_at").cast("double")))


def window(df, start: float | None, end: float):
    """Tickets créés dans la fenêtre et dont le verdict était connu à sa fin (embargo)."""
    part = df.filter((F.col("_t") < end) & (F.col("_due") <= end))
    return part if start is None else part.filter(F.col("_t") >= start)


def classifiers() -> dict:
    c = conf()["ml"]
    label = {"labelCol": "sla_breached"}
    return {SIMPLE: (LogisticRegression(**label, **c["logistic"]), INITIAL),
            RICH: (LogisticRegression(**label, **c["logistic"]), ENRICHED),
            "Random Forest": (RandomForestClassifier(**label, **c["forest"], seed=42), BASE),
            "Gradient Boosting": (GBTClassifier(**label, **c["boosting"], seed=42), BASE)}


def baseline(name: str, train, df):
    """Références sans apprentissage automatique : taux global, ou par catégorie et priorité."""
    overall = train.agg(F.avg("sla_breached")).first()[0]
    out = [F.col("sla_breached").cast("double").alias("label"), "ticket_id", "category",
           "initial_priority", "created_at"]
    if name == "Référence majoritaire":
        return df.select(*out, F.lit(float(overall)).alias("score"))
    by = train.groupBy("category", "initial_priority").agg(F.avg("sla_breached").alias("_r"))
    return (df.join(F.broadcast(by), ["category", "initial_priority"], "left")
            .select(*out, F.coalesce("_r", F.lit(overall)).alias("score")))


def out_of_fold(make, splits):
    """Scores de validation : chaque ticket est noté par un modèle appris avant sa période."""
    parts = [make(train, valid).withColumn("fold", F.lit(i))
             for i, (train, valid) in enumerate(splits)]
    out = parts[0]
    for part in parts[1:]:
        out = out.unionByName(part)
    return out.persist()


def mean_areas(pred) -> dict:
    """Moyenne par validation : mélanger des périodes au taux de base différent fausserait l'aire."""
    folds = [areas(pred.filter(F.col("fold") == i)) for i in range(len(conf()["ml"]["validation_folds"]))]
    return {k: sum(f[k] for f in folds) / len(folds) for k in folds[0]}


def days_of(pred) -> int:
    return pred.select(F.to_date("created_at")).distinct().count()


def explore(splits) -> None:
    grid = [(f"LR {n} reg={r} enet={e}", LogisticRegression(
                labelCol="sla_breached", maxIter=80, regParam=r, elasticNetParam=e), v)
            for n, v in (("initiale", INITIAL), ("enrichie", ENRICHED))
            for r, e in ((.0001, 0.), (.001, 0.), (.01, 0.), (.001, 1.))]
    grid += [(f"RF profondeur={d} feuille={m}", RandomForestClassifier(
                labelCol="sla_breached", numTrees=60, maxDepth=d, minInstancesPerNode=m,
                subsamplingRate=.7, seed=42), BASE) for d, m in ((7, 50), (9, 20))]
    grid += [(f"GBT profondeur={d} itérations={n}", GBTClassifier(
                labelCol="sla_breached", maxDepth=d, maxIter=n, stepSize=.1, minInstancesPerNode=50,
                seed=42), BASE) for d, n in ((3, 40), (4, 40))]
    weighted = LogisticRegression(labelCol="sla_breached", maxIter=80, regParam=.001, weightCol="_w")
    grid.append(("LR enrichie, classes pondérées", weighted, ENRICHED))
    with mlflow.start_run(run_name="Exploration des hyperparamètres"):
        for name, classifier, numeric in grid:
            def make(train, valid, classifier=classifier, numeric=numeric):
                rate = train.agg(F.avg("sla_breached")).first()[0]
                train = train.withColumn("_w", F.when(F.col("sla_breached") == 1, .5 / rate)
                                         .otherwise(.5 / (1 - rate)))
                return scored(pipeline(classifier, numeric).fit(train), valid)
            pred = out_of_fold(make, splits)
            result = {**mean_areas(pred), "ece": calibration_error(calibration(pred))}
            with mlflow.start_run(run_name=name, nested=True):
                mlflow.log_params({"variables": len(numeric), **{
                    p.name: v for p, v in classifier.extractParamMap().items()
                    if isinstance(v, (int, float, str, bool))}})
                mlflow.log_metrics({f"validation_{k}": v for k, v in result.items()})
            print(f"{name:40s} " + " ".join(f"{k}={v:.4f}" for k, v in result.items()), flush=True)
            pred.unpersist()


def replay_frame(pred, facts):
    """Tickets d'une période, en heures, pour rejouer les stratégies de priorisation."""
    hours = lambda c: F.unix_timestamp(c) / 3600.0
    never = F.lit(1e12)
    return pred.select("ticket_id", "score", "label").join(facts, "ticket_id").select(
        hours("created_at").alias("created"), hours("sla_due_at").alias("due"),
        F.coalesce(hours("first_resolved_at"), never).alias("resolved"),
        F.coalesce(hours("first_taken_at"), never).alias("taken"), "score",
        F.col("initial_priority").alias("priority"), F.col("label").cast("int").alias("breached")
    ).toPandas()


METRICS = ["accuracy", "precision", "recall", "f1", "roc_auc", "pr_auc", "brier"]


class Report:
    """Accumule les résultats détaillés, puis les publie d'un bloc."""

    TABLES = {
        "ml_evaluation": "jeu string, modele string, version string, seuil double, lignes long, "
                         "taux_depassement double, part_signalee double, "
                         + ", ".join(f"{m} double" for m in METRICS) + ", ece double, "
                         "precision_k double, rappel_k double, lift_k double, k int, retenu boolean",
        "ml_courbes": "jeu string, modele string, seuil double, vp long, fp long, fn long, vn long",
        "ml_calibration": "jeu string, modele string, tranche int, lignes long, score_moyen double, "
                          "frequence_observee double",
        "ml_segments": "jeu string, modele string, dimension string, valeur string, lignes long, "
                       "taux_depassement double, part_signalee double, precision double, "
                       "recall double, roc_auc double, pr_auc double, brier double",
        "ml_priorisation": "jeu string, strategie string, capacite_heure int, interventions long, "
                           "depassements_evites long, depassements_total long, "
                           "precision_interventions double, part_evitee double, "
                           "part_evitee_ponderee double",
    }

    def __init__(self):
        self.rows = {name: [] for name in self.TABLES}

    def add(self, jeu: str, name: str, version: str, pred, threshold: float, chosen: bool,
            detail: bool = False, auc: dict | None = None) -> dict:
        points, k = curve(pred), conf()["decision"]["daily_capacity"]
        c = points[round(threshold * 100)]
        total, bins = sum(c[x] for x in ("vp", "fp", "fn", "vn")), calibration(pred)
        result = {**rates(c), **(auc or areas(pred)), "ece": calibration_error(bins), **at_k(pred, k)}
        self.rows["ml_evaluation"].append((
            jeu, name, version, threshold, total, (c["vp"] + c["fn"]) / total,
            (c["vp"] + c["fp"]) / total, *[float(result[m]) for m in METRICS], float(result["ece"]),
            result["precision_k"], result["recall_k"], result["lift_k"], k, chosen))
        self.rows["ml_courbes"] += [(jeu, name, p["seuil"], p["vp"], p["fp"], p["fn"], p["vn"])
                                    for p in points]
        self.rows["ml_calibration"] += [(jeu, name, *b) for b in bins]
        if detail:
            self.rows["ml_segments"] += [(jeu, name, *s) for s in segments(pred, threshold)]
        return {**result, "matrice": c}

    def backtest(self, jeu: str, frame, model: dict) -> None:
        columns = [c.split()[0] for c in self.TABLES["ml_priorisation"].split(", ")][1:]
        for r in compare(frame, model, conf()["decision"]["action_lead_hours"]):
            self.rows["ml_priorisation"].append((jeu, *[r[c] for c in columns]))
            print(f"  {jeu} | {r['capacite_heure']}/h | {r['strategie']:28s} "
                  f"précision={r['precision_interventions']:.3f} évités={r['part_evitee']:.3f} "
                  f"pondéré={r['part_evitee_ponderee']:.3f}", flush=True)

    def publish(self, spark, keep_other_sets: bool = False) -> None:
        for name, schema in self.TABLES.items():
            df = spark.createDataFrame(self.rows[name], schema)
            if keep_other_sets:
                old = spark.read.format("delta").load(table("gold", name))
                df = old.join(df.select("jeu").distinct(), "jeu", "left_anti").unionByName(df)
                df = spark.createDataFrame(df.collect(), schema)   # lu avant d'écraser la table
            save(df, name)
        publish(spark, list(self.TABLES))


def choose(scores: dict[str, float]) -> str:
    """Meilleur PR-AUC de validation, sauf si un modèle explicable est à moins d'une marge."""
    best = max(scores, key=scores.get)
    explainable = max((n for n in scores if n in EXPLAINABLE), key=scores.get)
    margin = conf()["ml"]["explainability_margin"]
    return explainable if scores[best] - scores[explainable] < margin else best


def register(spark, model, meta: dict, run_id: str, tables: dict) -> str:
    """Archive le pipeline dans MLflow comme « candidat ». Le modèle actif n'est pas touché."""
    shutil.rmtree(CANDIDATE, ignore_errors=True)
    model.write().overwrite().save(str(CANDIDATE / "pipeline"))
    with mlflow.start_run(run_id=run_id):
        mlflow.log_artifacts(str(CANDIDATE / "pipeline"), "spark_model")
        mlflow.log_dict(meta, "decision.json")
        mlflow.set_tag("retenu", "oui")
    client = mlflow.MlflowClient()
    try:
        client.create_registered_model(REGISTRY)
    except mlflow.exceptions.MlflowException:
        pass  # déjà créé par un entraînement précédent
    version = str(client.create_model_version(
        REGISTRY, f"runs:/{run_id}/spark_model", run_id).version)
    client.set_registered_model_alias(REGISTRY, "candidat", version)
    for row in tables["ml_evaluation"][1]:
        row[2] = version if row[-1] else ""
    for name, (schema, rows) in tables.items():
        spark.createDataFrame([tuple(r) for r in rows], schema).write.parquet(str(CANDIDATE / "tables" / name))
    (CANDIDATE / "meta.json").write_text(
        json.dumps({**meta, "version": version, "run_id": run_id}, ensure_ascii=False), encoding="utf-8")
    return version


def compare_with_active(spark, candidate: dict, version: str, test, run_id: str) -> None:
    """Candidat et modèle actif mesurés sur les mêmes tickets récents. Information, pas décision."""
    from pyspark.ml import PipelineModel

    active = json.loads((Path(MODEL_DIR, "current") / "meta.json").read_text(encoding="utf-8"))
    rows = []
    for role, number, pred, threshold in (
            ("candidat", version, candidate["test"], candidate["threshold"]),
            ("actif", active["version"],
             scored(PipelineModel.load(str(Path(MODEL_DIR, "current", "pipeline"))), test), active["threshold"])):
        pred = pred.persist()
        m = {**rates(curve(pred)[round(threshold * 100)]), **areas(pred),
             "ece": calibration_error(calibration(pred))}
        rows.append([role, number, threshold, pred.count(), *[float(m[k]) for k in (*METRICS, "ece")]])
    gain, loss = rows[0][4 + METRICS.index("pr_auc")] - rows[1][4 + METRICS.index("pr_auc")], \
        rows[0][4 + METRICS.index("brier")] - rows[1][4 + METRICS.index("brier")]
    margin = conf()["ml"]["explainability_margin"]
    advice = ("promotion à étudier" if gain > margin and loss <= 0 else
              "conserver le modèle actif" if gain < -margin else "équivalents")
    now = datetime.now(timezone.utc)
    save(spark.createDataFrame([(*r, advice, run_id, now) for r in rows],
         "role string, version string, seuil double, lignes long, "
         + ", ".join(f"{m} double" for m in (*METRICS, "ece"))
         + ", avis string, run_id string, calcule_le timestamp"), "ml_candidat")
    publish(spark, ["ml_candidat"])
    print(f"Candidat version {version} contre actif version {active['version']} : {advice} "
          f"(PR-AUC {gain:+.4f}, Brier {loss:+.4f}). Mise en service : python -m ml.promote")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--explorer", action="store_true")
    parser.add_argument("--deployer", action="store_true",
                        help="met aussitôt le candidat en service (automatique au premier entraînement)")
    args = parser.parse_args()
    with job_run("ml_explore" if args.explorer else "ml_train") as job:
        spark = session("ml-train")
        data = labelled(spark).persist()
        c, d = conf()["ml"], conf()["decision"]
        cut = c["train_fraction"] + c["validation_fraction"]
        marks = sorted({x for fold in c["validation_folds"] for x in fold} | {cut})
        at = dict(zip(marks, data.approxQuantile("_t", marks, 0.0005)))
        end = at[cut]
        splits = [(window(data, None, at[a]).persist(), window(data, at[a], at[b]).persist())
                  for a, b in c["validation_folds"]]
        dev, test = window(data, None, end).persist(), data.filter(F.col("_t") >= end).persist()
        sizes = {"train": dev.count(), "validation": sum(v.count() for _, v in splits),
                 "test": test.count()}
        if min([t.count() for t, _ in splits] + [v.count() for _, v in splits] + [sizes["test"]]) < 30:
            raise ValueError(f"Volume insuffisant pour un découpage temporel : {sizes}")
        job["rows"] = data.count()
        mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
        mlflow.set_experiment("supportai-risque-sla")
        if args.explorer:
            return explore(splits)

        iso = lambda s: datetime.fromtimestamp(s, timezone.utc).isoformat()
        span = data.agg(F.min("_t"), F.max("_t")).first()
        common = {"seed": 42, "protocole": "origine glissante, 3 validations", "test_from": iso(end),
                  "embargo": "échéance avant la frontière", **{f"rows_{k}": v for k, v in sizes.items()},
                  **{f"validation_{i + 1}": f"{iso(at[a])} → {iso(at[b])}"
                     for i, (a, b) in enumerate(c["validation_folds"])}}
        strategy, models = d["threshold_strategy"], classifiers()
        report, metrics_rows, confusion_rows, results = Report(), [], [], {}
        for name in ["Référence majoritaire", "Référence par règle", *models]:
            with mlflow.start_run(run_name=name) as run:
                if name in models:
                    classifier, numeric = models[name]
                    oof = out_of_fold(
                        lambda a, b: scored(pipeline(classifier, numeric).fit(a), b), splits)
                    model = pipeline(classifier, numeric).fit(dev)
                    on_test = scored(model, test).persist()
                    mlflow.log_params({p.name: v for p, v in classifier.extractParamMap().items()
                                       if isinstance(v, (int, float, str, bool))})
                else:
                    model, numeric = None, None
                    oof = out_of_fold(lambda a, b: baseline(name, a, b), splits)
                    on_test = baseline(name, dev, test).persist()
                options = thresholds(curve(oof), days_of(oof), d)
                threshold = options[strategy]
                results[name] = {"model": model, "numeric": numeric, "oof": oof, "test": on_test,
                                 "options": options, "run_id": run.info.run_id}
                valid = report.add("validation", name, "", oof, threshold, False, name in models,
                                   auc=mean_areas(oof))
                final = report.add("test", name, "", on_test, threshold, False, name in models)
                results[name]["pr_auc"] = valid["pr_auc"]
                m = final.pop("matrice")
                valid.pop("matrice")
                mlflow.log_params({**common, "modele": name, "seuil": threshold,
                                   "strategie_seuil": strategy,
                                   **{f"seuil_{k}": v for k, v in options.items()}})
                mlflow.log_metrics({f"validation_{k}": float(v) for k, v in valid.items()})
                mlflow.log_metrics({f"test_{k}": float(v) for k, v in final.items()})
                mlflow.log_dict({k: m[k] for k in ("vp", "fp", "fn", "vn")}, "matrice_confusion_test.json")
                metrics_rows.append((name, threshold, *[float(final[k]) for k in METRICS[:6]],
                                     float(valid["pr_auc"]), run.info.run_id))
                confusion_rows.append((name, m["vn"], m["fp"], m["fn"], m["vp"]))
                print(f"{name:32s} seuil={threshold:.2f} | validation "
                      + " ".join(f"{k}={v:.4f}" for k, v in valid.items()) + "\n" + " " * 33
                      + "test " + " ".join(f"{k}={v:.4f}" for k, v in final.items())
                      + f" {m} {options}", flush=True)

        # Choix sur la validation uniquement.
        chosen = choose({n: results[n]["pr_auc"] for n in models})
        best = results[chosen]
        facts = spark.read.format("delta").load(table("gold", "fact_tickets")).persist()
        rows = landmark.snapshots(best["oof"], facts).persist()
        updated = landmark.fit(rows)
        parameters = landmark.parameters(updated, rows, d)
        report.backtest("validation", replay_frame(best["oof"], facts), parameters)
        report.backtest("test", replay_frame(best["test"], facts), parameters)
        names = feature_names(best["model"], dev, best["numeric"])
        last = best["model"].stages[-1]
        weights = (last.coefficients if chosen in EXPLAINABLE else last.featureImportances).toArray()
        now = datetime.now(timezone.utc)
        meta = {"name": chosen, "threshold": best["options"][strategy], "strategy": strategy,
                "thresholds": best["options"], "trained_at": now.isoformat(),
                "train_from": iso(span[0]), "test_from": iso(end), "test_to": iso(span[1]),
                "folds": [[iso(at[a]), iso(at[b])] for a, b in c["validation_folds"]],
                "sizes": sizes, "landmark": parameters}
        ranked = sorted(zip(names, map(float, weights)), key=lambda x: -abs(x[1]))
        rate = lambda df, col: float(df.agg(F.avg(col)).first()[0])
        for name in report.TABLES:
            report.rows[name] = [list(r) for r in report.rows[name]]
        for row in report.rows["ml_evaluation"]:
            row[-1] = row[1] == chosen
        tables = {
            "ml_metrics": ("modele string, seuil double, accuracy double, precision double, recall double, "
                           "f1 double, roc_auc double, pr_auc double, pr_auc_validation double, run_id string, "
                           "retenu boolean, calcule_le timestamp",
                           [(*r, r[0] == chosen, now) for r in metrics_rows]),
            "ml_confusion": ("modele string, vrais_negatifs long, faux_positifs long, faux_negatifs long, "
                             "vrais_positifs long", confusion_rows),
            "ml_importance": ("variable string, poids double, modele string",
                              [(n, w, chosen) for n, w in ranked]),
            "ml_datasets": ("jeu string, lignes long, taux_depassement double", [
                ("train", sizes["train"], rate(dev, "sla_breached")),
                ("validation", sizes["validation"], rate(best["oof"], "label")),
                ("test", sizes["test"], rate(test, "sla_breached"))]),
            **{name: (schema, report.rows[name]) for name, schema in report.TABLES.items()}}
        version = register(spark, best["model"], meta, best["run_id"], tables)
        print(f"Modèle candidat : {chosen} (version {version}, seuil {meta['threshold']})")
        if args.deployer or not Path(MODEL_DIR, "current").exists():
            from ml.promote import promote
            promote(spark)
        else:
            compare_with_active(spark, {"test": best["test"], "threshold": meta["threshold"]}, version, test,
                                best["run_id"])


if __name__ == "__main__":
    main()
