"""Prévision du nombre de tickets créés, heure par heure, sur les 7 jours suivants.

Chaque nuit à 0 h UTC (« origine »), on prévoit les 168 heures suivantes avec les seules données
antérieures à l'origine. Deux références saisonnières simples sont comparées à deux régressions
MLlib. Le choix se fait sur la validation ; une référence est conservée si aucun modèle ne fait
mieux. La période de test, postérieure, n'est mesurée qu'ensuite.

    python -m ml.forecast
"""
import os
from datetime import timedelta

import mlflow
from pyspark.ml import Pipeline
from pyspark.ml.feature import OneHotEncoder, VectorAssembler
from pyspark.ml.regression import GBTRegressor, GeneralizedLinearRegression
from pyspark.sql import functions as F

from spark.common import conf, job_run, session, table
from spark.gold import publish, save

WEEK = "Même heure, semaine précédente"
MONTH = "Même heure, moyenne de 4 semaines"
POISSON = "Régression de Poisson"
BOOSTED = "Gradient Boosting"
BASELINES = {WEEK: "lag_1", MONTH: "mean_4"}


def hourly(spark, facts):
    """Volume par heure, heures vides comprises, jusqu'au dernier jour complet."""
    facts.select("created_at").createOrReplaceTempView("creations")
    return spark.sql("""
        WITH b AS (SELECT date_trunc('DAY', min(created_at)) + INTERVAL 1 DAY AS lo,
                          date_trunc('DAY', max(created_at)) AS hi FROM creations),
        h AS (SELECT explode(sequence(lo, hi - INTERVAL 1 HOUR, INTERVAL 1 HOUR)) AS h FROM b),
        n AS (SELECT date_trunc('HOUR', created_at) AS h, count(*) AS n FROM creations GROUP BY 1)
        SELECT h.h, cast(coalesce(n.n, 0) AS double) AS n FROM h LEFT JOIN n ON n.h = h.h""")


def frame(spark, hours):
    """Une ligne par origine et par heure à prévoir ; `actual` est nul pour le futur."""
    hours.createOrReplaceTempView("volumes")
    lags = ", ".join(f"l{k}.n AS lag_{k}" for k in range(1, 5))
    joins = " ".join(f"JOIN volumes l{k} ON l{k}.h = t.target - INTERVAL {168 * k} HOURS" for k in range(1, 5))
    return spark.sql(f"""
        WITH b AS (SELECT min(h) + INTERVAL 28 DAYS AS lo, max(h) + INTERVAL 1 HOUR AS hi FROM volumes),
        o AS (SELECT explode(sequence(lo, hi, INTERVAL 1 DAY)) AS origin FROM b),
        levels AS (SELECT o.origin, avg(v.n) AS level_28,
                          avg(CASE WHEN v.h >= o.origin - INTERVAL 7 DAYS THEN v.n END) AS level_7
                   FROM o JOIN volumes v ON v.h >= o.origin - INTERVAL 28 DAYS AND v.h < o.origin
                   GROUP BY o.origin),
        t AS (SELECT *, origin + make_interval(0, 0, 0, 0, step) AS target
              FROM levels LATERAL VIEW explode(sequence(0, 167)) AS step)
        SELECT t.origin, t.target, floor(t.step / 24) AS day_ahead, a.n AS actual, {lags},
               (l1.n + l2.n + l3.n + l4.n) / 4 AS mean_4, hour(t.target) AS hour,
               weekday(t.target) AS weekday, ln(t.level_7 + 0.1) AS log_level_7,
               ln(t.level_28 + 0.1) AS log_level_28,
               ln((l1.n + l2.n + l3.n + l4.n) / 4 + 0.1) AS log_mean_4
        FROM t {joins} LEFT JOIN volumes a ON a.h = t.target""")


def candidates() -> dict:
    encode = OneHotEncoder(inputCols=["hour", "weekday"], outputCols=["hour_vec", "weekday_vec"])
    linear = VectorAssembler(inputCols=["log_level_7", "log_level_28", "log_mean_4", "hour_vec",
                                        "weekday_vec"], outputCol="features")
    trees = VectorAssembler(inputCols=["log_level_7", "log_level_28", "lag_1", "mean_4", "hour",
                                       "weekday", "day_ahead"], outputCol="features")
    return {
        POISSON: Pipeline(stages=[encode, linear, GeneralizedLinearRegression(
            family="poisson", link="log", labelCol="actual", regParam=1e-3, maxIter=50)]),
        BOOSTED: Pipeline(stages=[trees, GBTRegressor(
            labelCol="actual", maxIter=60, maxDepth=5, stepSize=0.1, subsamplingRate=0.7, seed=42)])}


def predict(name: str, model, df):
    out = (df.withColumn("predicted", F.col(BASELINES[name])) if name in BASELINES
           else model.transform(df).withColumnRenamed("prediction", "predicted"))
    return out.select("origin", "target", "day_ahead", "actual",
                      F.greatest("predicted", F.lit(0.0)).alias("predicted"))


def daily(pred):
    return pred.groupBy("origin", "day_ahead", F.to_date("target").alias("day")).agg(
        F.sum("actual").alias("actual"), F.sum("predicted").alias("predicted"))


def errors(pred) -> dict:
    gap = F.col("actual") - F.col("predicted")
    r = pred.agg(F.avg(F.abs(gap)).alias("mae"), F.sqrt(F.avg(gap * gap)).alias("rmse"),
                 (F.sum(F.abs(gap)) / F.sum("actual")).alias("wape")).first()
    return {k: float(r[k]) for k in ("mae", "rmse", "wape")}


def choose(scores: dict[str, float]) -> str:
    """WAPE de validation le plus bas ; à égalité, la référence simple l'emporte."""
    return min(scores, key=lambda name: (round(scores[name], 4), name not in BASELINES))


def main() -> None:
    with job_run("ml_forecast") as job:
        spark, c = session("ml-forecast"), conf()["forecast"]
        hours = hourly(spark, spark.read.format("delta").load(table("gold", "fact_tickets"))).persist()
        data = frame(spark, hours).persist()
        origin = data.agg(F.max("origin")).first()[0]          # aujourd'hui : rien n'est observé après
        test_from = origin - timedelta(days=c["test_days"])
        valid_from = test_from - timedelta(days=c["validation_days"])
        known = data.filter("actual IS NOT NULL")
        # Les cibles d'un jeu précèdent toutes la première origine du suivant.
        before = lambda end: known.filter(F.col("target") < F.lit(end))
        complete = lambda lo, hi: known.filter((F.col("origin") >= F.lit(lo)) & (F.col("target") < F.lit(hi)))
        train, valid = before(valid_from).persist(), complete(valid_from, test_from).persist()
        test = complete(test_from, origin).persist()
        job["rows"] = hours.count()

        mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
        mlflow.set_experiment("supportai-prevision-charge")
        rows, scores, models = [], {}, candidates()
        for name in [*BASELINES, *models]:
            with mlflow.start_run(run_name=name):
                mlflow.log_params({"horizon_jours": 7, "validation_depuis": str(valid_from),
                                   "test_depuis": str(test_from), "lignes_train": train.count()})
                on_valid = predict(name, models[name].fit(train) if name in models else None, valid)
                # Pour le test, le modèle est réajusté avec la validation, comme en exploitation.
                on_test = predict(name, models[name].fit(before(test_from)) if name in models else None, test)
                for jeu, pred in (("validation", on_valid), ("test", on_test)):
                    for grain, df in (("heure", pred), ("jour", daily(pred))):
                        e = errors(df)
                        rows.append((jeu, name, grain, e["mae"], e["rmse"], e["wape"]))
                        mlflow.log_metrics({f"{jeu}_{grain}_{k}": v for k, v in e.items()})
                        print(f"{jeu:10s} {grain:5s} {name:34s} " + " ".join(f"{k}={v:.3f}" for k, v in e.items()),
                              flush=True)
                scores[name] = next(r[5] for r in rows if r[:3] == ("validation", name, "heure"))
        chosen = choose(scores)
        print("Méthode retenue :", chosen)

        fit = lambda end: models[chosen].fit(before(end)) if chosen in models else None
        # Intervalle : écarts relatifs quotidiens observés sur la validation, vérifiés sur le test.
        ratio = daily(predict(chosen, fit(valid_from), valid)).withColumn(
            "r", F.col("actual") / F.greatest("predicted", F.lit(1.0)))
        low, high = ratio.approxQuantile("r", [0.1, 0.9], 0.001)
        past = daily(predict(chosen, fit(test_from), test)).persist()
        coverage = float(past.agg(F.avg(((F.col("actual") >= low * F.col("predicted"))
                                         & (F.col("actual") <= high * F.col("predicted"))).cast("int"))).first()[0])
        by_day = hours.groupBy(F.to_date("h").alias("day")).agg(F.sum("n").alias("n")).orderBy(F.desc("day"))
        busy = by_day.limit(90).approxQuantile("n", [0.9], 0.0)[0]
        print(f"Intervalle quotidien ×{low:.2f} à ×{high:.2f}, couverture sur le test {coverage:.1%} ; "
              f"forte charge à partir de {busy:.0f} tickets/jour")

        future = predict(chosen, fit(origin), data.filter(F.col("origin") == F.lit(origin)))
        save(future.select(F.col("target").alias("heure"), F.col("predicted").alias("prevu")), "prevision_heure")
        save(daily(future).select(
            F.col("day").alias("jour"), F.col("predicted").alias("prevu"), (F.col("predicted") * low).alias("bas"),
            (F.col("predicted") * high).alias("haut"), F.lit(busy).alias("seuil_forte_charge"),
            (F.col("predicted") >= busy).alias("forte_charge"), F.lit(chosen).alias("methode"),
            F.lit(origin).alias("origine"), F.lit(coverage).alias("couverture_test")), "prevision_jour")
        # Prévisions faites la veille pour le lendemain, comparées au réel.
        save(past.filter("day_ahead = 0").select(
            F.col("day").alias("jour"), F.col("actual").alias("reel"), F.col("predicted").alias("prevu")),
            "prevision_suivi")
        save(spark.createDataFrame([(*r, r[1] == chosen) for r in rows],
             "jeu string, methode string, grain string, mae double, rmse double, wape double, retenue boolean"),
             "prevision_evaluation")
        publish(spark, ["prevision_heure", "prevision_jour", "prevision_suivi", "prevision_evaluation"])


if __name__ == "__main__":
    main()
