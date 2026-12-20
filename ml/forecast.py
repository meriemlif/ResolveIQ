"""Prévision du nombre de tickets créés, heure par heure, sur les 7 jours suivants.

Chaque nuit à 0 h UTC (« origine »), on prévoit les 168 heures suivantes avec les seules données
antérieures à l'origine. Deux références saisonnières simples sont comparées à deux régressions
MLlib. La méthode est choisie par grain (heure, jour) et par horizon, sur trois validations à origine
glissante ; une référence est conservée si aucun modèle n'apporte un vrai gain. Le test suit. Comme il a
été consulté pendant la mise au point, un historique réservé (autre graine) sert de contrôle final.

    python -m ml.forecast [--reserve]
"""
import argparse
import os
from datetime import timedelta

import mlflow
from pyspark.ml import Pipeline
from pyspark.ml.feature import OneHotEncoder, VectorAssembler
from pyspark.ml.regression import GBTRegressor, GeneralizedLinearRegression
from pyspark.sql import functions as F

from spark.common import conf, exists, job_run, session, table
from spark.gold import publish, save

WEEK = "Même heure, semaine précédente"
MONTH = "Même heure, moyenne de 4 semaines"
POISSON = "Régression de Poisson"
BOOSTED = "Gradient Boosting"
SELECTION = "Sélection par horizon"
HORIZONS = ("J+1", "J+2 à J+3", "J+4 à J+7")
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
            labelCol="actual", maxIter=40, maxDepth=4, stepSize=0.1, subsamplingRate=0.7, seed=42)])}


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


def horizon(column: str = "day_ahead"):
    """Trois horizons de décision : demain, le milieu de semaine, la fin de semaine à venir."""
    return F.when(F.col(column) == 0, HORIZONS[0]).when(F.col(column) <= 2, HORIZONS[1]).otherwise(HORIZONS[2])


def measure(pred) -> list[tuple]:
    """(grain, horizon, mae, rmse, wape) ; « Tous » couvre les 7 jours."""
    out = []
    for grain, df in (("heure", pred), ("jour", daily(pred))):
        for h in ("Tous", *HORIZONS):
            part = df if h == "Tous" else df.filter(horizon() == F.lit(h))
            out.append((grain, h, *errors(part).values()))
    return out


def choose(scores: dict[str, float], margin: float = 0.005) -> str:
    """WAPE moyen de validation le plus bas ; une référence simple l'emporte si elle est à moins de
    `margin` : un modèle doit apporter un vrai gain pour être préféré."""
    best = min(scores, key=scores.get)
    simple = min((n for n in scores if n in BASELINES), key=scores.get)
    return simple if scores[simple] - scores[best] < margin else best


def select(rows: list[tuple]) -> dict[tuple[str, str], str]:
    """Méthode retenue par grain et horizon, d'après la moyenne des validations."""
    chosen = {}
    for grain in ("heure", "jour"):
        for h in HORIZONS:
            by_method: dict[str, list[float]] = {}
            for jeu, name, g, hz, _, _, wape in rows:
                if jeu.startswith("validation") and (g, hz) == (grain, h):
                    by_method.setdefault(name, []).append(wape)
            chosen[grain, h] = choose({n: sum(v) / len(v) for n, v in by_method.items()})
    return chosen


def combine(preds: dict, chosen: dict, grain: str):
    """Assemble, horizon par horizon, la prévision de la méthode retenue."""
    parts = [(preds[chosen[grain, h]] if grain == "heure" else daily(preds[chosen[grain, h]]))
             .filter(horizon() == F.lit(h)).withColumn("methode", F.lit(chosen[grain, h])) for h in HORIZONS]
    return parts[0].unionByName(parts[1]).unionByName(parts[2])


def evaluate(data, start, end, rows: list, jeu: str, log) -> dict:
    """Apprend avant `start`, prévoit chaque nuit jusqu'à `end`. Retourne les prévisions par méthode."""
    known = data.filter("actual IS NOT NULL")
    train = known.filter(F.col("target") < F.lit(start)).persist()
    part = known.filter((F.col("origin") >= F.lit(start)) & (F.col("target") < F.lit(end))).persist()
    models, preds = candidates(), {}
    for name in [*BASELINES, *models]:
        preds[name] = predict(name, models[name].fit(train) if name in models else None, part).persist()
        for grain, h, *e in measure(preds[name]):
            rows.append((jeu, name, grain, h, *e))
            if h == "Tous":
                log(name, {f"{jeu}_{grain}_{k}": v for k, v in zip(("mae", "rmse", "wape"), e)})
    train.unpersist()
    return preds


def prepare(spark, root: str = ""):
    path = f"{root}/lakehouse/gold/fact_tickets" if root else table("gold", "fact_tickets")
    hours = hourly(spark, spark.read.format("delta").load(path)).persist()
    data = frame(spark, hours).persist()
    return hours, data, data.agg(F.max("origin")).first()[0]


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reserve", action="store_true",
                        help="mesure aussi la sélection sur l'historique réservé (une seule fois)")
    args = parser.parse_args()
    with job_run("ml_forecast") as job:
        spark, c = session("ml-forecast"), conf()["forecast"]
        hours, data, origin = prepare(spark)
        job["rows"] = hours.count()
        test_from = origin - timedelta(days=c["test_days"])
        mlflow.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
        mlflow.set_experiment("supportai-prevision-charge")
        runs = {}

        def log(name: str, metrics: dict) -> None:
            with mlflow.start_run(run_id=runs.get(name), run_name=None if name in runs else name) as run:
                runs[name] = run.info.run_id
                mlflow.log_metrics({k.replace("é", "e"): v for k, v in metrics.items()})

        rows, ratios = [], []
        # Origine glissante : chaque validation suit son apprentissage et précède le test. La première
        # couvre le pic de novembre-décembre 2025, les autres des périodes plus calmes.
        folds = [(test_from - timedelta(days=before), test_from - timedelta(days=before - c["fold_days"]))
                 for before in c["folds_before_test"]]
        kept = [evaluate(data, lo, hi, rows, f"validation {i}", log) for i, (lo, hi) in enumerate(folds, 1)]
        chosen = select(rows)
        for preds in kept:     # intervalle : écarts relatifs quotidiens observés en validation
            ratios.append(combine(preds, chosen, "jour").select(
                (F.col("actual") / F.greatest("predicted", F.lit(1.0))).alias("r")))
        low, high = ratios[0].union(ratios[1]).union(ratios[2]).approxQuantile("r", [0.1, 0.9], 0.001)
        inside = lambda df: float(df.agg(F.avg(((F.col("actual") >= low * F.col("predicted")) & (
            F.col("actual") <= high * F.col("predicted"))).cast("int"))).first()[0])

        def verify(preds: dict, jeu: str) -> tuple[float, object]:
            combined = {"heure": combine(preds, chosen, "heure"), "jour": combine(preds, chosen, "jour").persist()}
            for grain, df in combined.items():
                for h in ("Tous", *HORIZONS):
                    part = df if h == "Tous" else df.filter(horizon() == F.lit(h))
                    rows.append((jeu, SELECTION, grain, h, *errors(part).values()))
            return inside(combined["jour"]), combined["jour"]

        coverage, past = verify(evaluate(data, test_from, origin, rows, "test", log), "test")
        reserved = None
        old = table("gold", "prevision_evaluation")
        if args.reserve:
            _, other, last = prepare(spark, "/data/holdout")
            reserved, _ = verify(evaluate(other, last - timedelta(days=c["test_days"]), last, rows, "réserve", log),
                                 "réserve")
        elif exists(spark, old) and "horizon" in spark.read.format("delta").load(old).columns:
            rows += [tuple(r)[:7] for r in spark.read.format("delta").load(old).filter("jeu = 'réserve'").collect()]
        for r in rows:
            if r[3] == "Tous" or r[0] == "test":
                print(f"{r[0]:13s} {r[2]:5s} {r[3]:10s} {r[1]:34s} mae={r[4]:.2f} rmse={r[5]:.2f} wape={r[6]:.3f}")
        print("Retenu :", {f"{g}, {h}": n for (g, h), n in chosen.items()})

        by_day = hours.groupBy(F.to_date("h").alias("day")).agg(F.sum("n").alias("n")).orderBy(F.desc("day"))
        busy = by_day.limit(90).approxQuantile("n", [0.9], 0.0)[0]
        print(f"Intervalle ×{low:.2f} à ×{high:.2f} ; couverture test {coverage:.1%}, réserve {reserved} ; "
              f"forte charge à partir de {busy:.0f} tickets/jour")

        models, history = candidates(), data.filter("actual IS NOT NULL")
        ahead = data.filter(F.col("origin") == F.lit(origin))
        future = {n: predict(n, models[n].fit(history) if n in models else None, ahead)
                  for n in set(chosen.values())}
        save(combine(future, chosen, "heure").select(
            F.col("target").alias("heure"), F.col("predicted").alias("prevu"), "methode"), "prevision_heure")
        save(combine(future, chosen, "jour").select(
            F.col("day").alias("jour"), F.col("predicted").alias("prevu"), (F.col("predicted") * low).alias("bas"),
            (F.col("predicted") * high).alias("haut"), F.lit(busy).alias("seuil_forte_charge"),
            (F.col("predicted") >= busy).alias("forte_charge"), "methode", F.lit(origin).alias("origine"),
            F.lit(coverage).alias("couverture_test")), "prevision_jour")
        # Prévisions faites la veille pour le lendemain, comparées au réel.
        save(past.filter("day_ahead = 0").select(
            F.col("day").alias("jour"), F.col("actual").alias("reel"), F.col("predicted").alias("prevu")),
            "prevision_suivi")
        save(spark.createDataFrame([(*r, chosen.get((r[2], r[3])) == r[1]) for r in rows],
             "jeu string, methode string, grain string, horizon string, mae double, rmse double, wape double, "
             "retenue boolean"), "prevision_evaluation")
        publish(spark, ["prevision_heure", "prevision_jour", "prevision_suivi", "prevision_evaluation"])


if __name__ == "__main__":
    main()
