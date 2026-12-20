"""Surveillance de la dérive : variables, prédictions et performances, mesurées séparément.

Référence : tickets d'apprentissage du modèle actif. Période récente : derniers jours complets.
Le PSI compare deux répartitions ; ses seuils usuels (0,10 et 0,25) sont des conventions, pas des
tests statistiques. Aucune alerte ne déclenche de réentraînement : la décision reste humaine.

    python -m ml.drift
"""
import json
import math
from datetime import datetime, timedelta, timezone

from pyspark.ml import PipelineModel
from pyspark.sql import functions as F

from spark.common import conf, job_run, session, table
from spark.gold import publish, save

CATEGORIES = ["category", "initial_priority", "channel"]
NUMBERS = ["open_tickets", "arrivals_24h", "net_load_24h", "recent_breach_rate", "recent_sla_usage",
           "description_length"]


def psi(reference: dict, recent: dict) -> float:
    """Population Stability Index entre deux répartitions d'effectifs (classes vides lissées)."""
    keys = set(reference) | set(recent)
    a, b = sum(reference.values()), sum(recent.values())
    share = lambda counts, total, k: (counts.get(k, 0) + 0.5) / (total + 0.5 * len(keys))
    return sum((share(recent, b, k) - share(reference, a, k))
               * math.log(share(recent, b, k) / share(reference, a, k)) for k in keys)


def noise(classes: int, a: int, b: int) -> float:
    """PSI moyen attendu par simple hasard d'échantillonnage, sans aucune dérive."""
    return (classes - 1) * (1 / a + 1 / b)


def severity(value: float, watch: float, alert: float) -> str:
    return "derive" if value >= alert else "a_surveiller" if value >= watch else "stable"


def counts(df, column) -> dict:
    return {r["k"]: r["count"] for r in df.groupBy(column.alias("k")).count().collect()}


def buckets(name: str, edges: list[float]):
    """Classe d'une valeur numérique, d'après les déciles de la référence."""
    return sum((F.col(name) > e).cast("int") for e in edges)


def main() -> None:
    from ml.evaluation import areas, calibration, calibration_error, curve, rates, scored
    from ml.predict import CURRENT
    from ml.train import labelled, window

    with job_run("ml_drift") as job:
        spark, c = session("ml-drift"), conf()["drift"]
        meta = json.loads((CURRENT / "meta.json").read_text(encoding="utf-8"))
        model = PipelineModel.load(str(CURRENT / "pipeline"))
        everything = spark.read.format("delta").load(table("gold", "ml_features"))
        end = everything.agg(F.date_trunc("DAY", F.max("created_at"))).first()[0]
        start = end - timedelta(days=c["recent_days"])
        data = labelled(spark)
        reference = window(data, None, datetime.fromisoformat(meta["test_from"]).timestamp()).persist()
        recent = everything.filter((F.col("created_at") >= F.lit(start)) & (F.col("created_at") < F.lit(end))).persist()
        a, b = reference.count(), recent.count()
        job["rows"] = b
        now, rows = datetime.now(timezone.utc), []

        def compare(family: str, name: str, left, right, column) -> None:
            x, y = counts(left, column), counts(right, column)
            value = psi(x, y)
            rows.append((family, name, value, noise(len(set(x) | set(y)), a, b),
                         severity(value, c["psi_watch"], c["psi_alert"]),
                         json.dumps({str(k): [x.get(k, 0) / a, y.get(k, 0) / b] for k in sorted(set(x) | set(y))},
                                    ensure_ascii=False), a, b, start, end, now))

        for name in CATEGORIES:
            compare("variable", name, reference, recent, F.col(name))
        for name in NUMBERS:
            edges = sorted(set(reference.approxQuantile(name, [i / 10 for i in range(1, 10)], 0.001)))
            compare("variable", name, reference, recent, buckets(name, edges))
        before, after = scored(model, reference).persist(), scored(model, recent).persist()
        tenth = F.least(F.floor(F.col("score") * 10), F.lit(9))
        compare("prediction", "score", before, after, tenth)
        save(spark.createDataFrame(rows, "famille string, variable string, psi double, bruit_attendu double, "
             "niveau string, repartition string, lignes_reference long, lignes_recentes long, "
             "debut timestamp, fin timestamp, calcule_le timestamp"), "derive_variables")

        # Performances par semaine, seulement sur les tickets dont l'échéance est passée.
        validation = spark.read.format("delta").load(table("gold", "ml_evaluation")).filter(
            (F.col("jeu") == "validation") & (F.col("modele") == meta["name"])).first()
        weeks = []
        for i in range(c["performance_weeks"], 0, -1):
            lo, hi = end - timedelta(days=7 * i), end - timedelta(days=7 * (i - 1))
            part = scored(model, data.filter((F.col("created_at") >= F.lit(lo)) & (F.col("created_at") < F.lit(hi)))).persist()
            n = part.count()
            closed = everything.filter((F.col("created_at") >= F.lit(lo)) & (F.col("created_at") < F.lit(hi))).count()
            positives = part.filter("label = 1").count()
            if n < c["minimum_rows"] or positives in (0, n):
                continue
            m, gap = areas(part), calibration_error(calibration(part))
            r = rates(curve(part)[round(meta["threshold"] * 100)])
            lost = validation["roc_auc"] - m["roc_auc"]
            level = ("derive" if lost >= c["auc_alert"] or gap >= c["calibration_alert"]
                     else "a_surveiller" if lost >= c["auc_watch"] or gap >= c["calibration_watch"] else "stable")
            weeks.append((lo, hi, n, n / closed, positives / n, r["precision"], r["recall"], float(m["roc_auc"]),
                          float(m["brier"]), float(gap), float(validation["roc_auc"]), level))
            part.unpersist()
        save(spark.createDataFrame(weeks, "debut timestamp, fin timestamp, tickets long, part_avec_verdict double, "
             "taux_depassement double, precision double, recall double, roc_auc double, brier double, ece double, "
             "roc_auc_validation double, niveau string"), "derive_performance")
        publish(spark, ["derive_variables", "derive_performance"])
        for r in rows:
            print(f"{r[0]:10s} {r[1]:20s} PSI={r[2]:.3f} (hasard {r[3]:.4f}) {r[4]}")
        for w in weeks:
            print(f"{w[0]:%d/%m} n={w[2]} verdicts={w[3]:.0%} dépassés={w[4]:.1%} précision={w[5]:.3f} "
                  f"rappel={w[6]:.3f} AUC={w[7]:.3f} ECE={w[9]:.3f} {w[11]}")


if __name__ == "__main__":
    main()
