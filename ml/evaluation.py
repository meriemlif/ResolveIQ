"""Mesures d'évaluation communes à l'entraînement et au jeu réservé.

Tout part d'un histogramme des scores par centième : la matrice de confusion de chaque seuil, les
courbes ROC et précision-rappel et le simulateur de l'application viennent du même comptage.
"""
from pyspark.ml.evaluation import BinaryClassificationEvaluator
from pyspark.ml.functions import vector_to_array
from pyspark.sql import Window
from pyspark.sql import functions as F

GRID = [i / 100 for i in range(101)]


def scored(model, df):
    """Scores d'un pipeline MLlib, avec les axes d'analyse."""
    return model.transform(df).select(
        "ticket_id", "category", "initial_priority", "created_at",
        F.col("sla_breached").cast("double").alias("label"),
        vector_to_array("probability")[1].alias("score"))


def curve(pred) -> list[dict]:
    """Matrice de confusion pour les seuils 0,00 à 1,00 (signalé si score >= seuil)."""
    bins = {r["b"]: (r["n"], r["p"]) for r in pred.groupBy(
        F.floor(F.col("score") * 100 + F.lit(1e-9)).cast("int").alias("b"))
        .agg(F.count("*").alias("n"), F.sum("label").alias("p")).collect()}
    total, positives = sum(n for n, _ in bins.values()), int(sum(p for _, p in bins.values()))
    rows, flagged, hits = [], 0, 0
    for i in range(100, -1, -1):
        n, p = bins.get(i, (0, 0))
        flagged, hits = flagged + n, hits + int(p)
        rows.append({"seuil": i / 100, "vp": hits, "fp": flagged - hits, "fn": positives - hits,
                     "vn": total - flagged - positives + hits})
    return rows[::-1]


def rates(c: dict) -> dict:
    tp, fp, fn, tn = c["vp"], c["fp"], c["fn"], c["vn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"accuracy": (tp + tn) / max(1, tp + fp + fn + tn), "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def areas(pred) -> dict:
    ev = BinaryClassificationEvaluator(rawPredictionCol="score", labelCol="label")
    return {"roc_auc": ev.evaluate(pred, {ev.metricName: "areaUnderROC"}),
            "pr_auc": ev.evaluate(pred, {ev.metricName: "areaUnderPR"}),
            "brier": pred.agg(F.avg(F.pow(F.col("score") - F.col("label"), 2))).first()[0]}


def thresholds(points: list[dict], days: float, c: dict) -> dict[str, float]:
    """Seuil retenu par chaque stratégie, à calculer sur la VALIDATION."""
    def cost(p):
        return c["cost_false_negative"] * p["fn"] + c["cost_false_positive"] * p["fp"]

    def first(keep, default):
        return next((p["seuil"] for p in points if keep(p)), default)

    useful = [p for p in points if p["vp"] + p["fp"]]
    return {
        "f1": max(useful, key=lambda p: rates(p)["f1"])["seuil"],
        "rappel": max((p["seuil"] for p in points if rates(p)["recall"] >= c["recall_target"]),
                      default=0.0),
        "precision": first(lambda p: p["vp"] + p["fp"] and rates(p)["precision"]
                           >= c["precision_target"], 1.0),
        "capacite": first(lambda p: (p["vp"] + p["fp"]) / days <= c["daily_capacity"], 1.0),
        "cout": min(points, key=cost)["seuil"],
    }


def calibration(pred) -> list[tuple]:
    """Par dixième de score : effectif, score moyen, fréquence réellement observée."""
    rows = (pred.groupBy(F.least(F.floor(F.col("score") * 10), F.lit(9)).cast("int").alias("tranche"))
            .agg(F.count("*").alias("n"), F.avg("score").alias("s"), F.avg("label").alias("o"))
            .orderBy("tranche").collect())
    return [(r["tranche"], r["n"], r["s"], r["o"]) for r in rows]


def calibration_error(rows: list[tuple]) -> float:
    return sum(n * abs(s - o) for _, n, s, o in rows) / max(1, sum(r[1] for r in rows))


def at_k(pred, k: int) -> dict:
    """Chaque jour, les k tickets créés au score le plus élevé : précision, rappel et lift."""
    day = F.to_date("created_at")
    rank = Window.partitionBy(day).orderBy(F.col("score").desc(), "ticket_id")
    row = (pred.withColumn("r", F.row_number().over(rank)).agg(
        F.sum(F.when(F.col("r") <= k, F.col("label"))).alias("hits"),
        F.count_if(F.col("r") <= k).alias("picked"), F.sum("label").alias("pos"),
        F.avg("label").alias("base")).first())
    precision = row["hits"] / row["picked"]
    return {"precision_k": precision, "recall_k": row["hits"] / max(1.0, row["pos"]),
            "lift_k": precision / row["base"] if row["base"] else 0.0}


def segments(pred, threshold: float) -> list[tuple]:
    """Mesures par catégorie, priorité et mois. Un segment sans les deux classes n'a pas d'AUC."""
    rows = []
    frames = {"Catégorie": F.col("category"), "Priorité": F.col("initial_priority"),
              "Mois": F.date_format("created_at", "yyyy-MM")}
    for name, column in frames.items():
        tagged = pred.withColumn("_v", column).persist()
        for value in sorted(r[0] for r in tagged.select("_v").distinct().collect()):
            part = tagged.filter(F.col("_v") == value)
            flag, label = F.col("score") >= threshold, F.col("label") == 1
            c = part.select(F.count_if(flag & label).alias("vp"), F.count_if(flag & ~label).alias("fp"),
                            F.count_if(~flag & label).alias("fn"),
                            F.count_if(~flag & ~label).alias("vn")).first().asDict()
            both = c["vp"] + c["fn"] and c["fp"] + c["vn"]
            a = areas(part) if both else {"roc_auc": None, "pr_auc": None, "brier": None}
            m, n = rates(c), sum(c.values())
            rows.append((name, value, n, (c["vp"] + c["fn"]) / n, (c["vp"] + c["fp"]) / n,
                         m["precision"], m["recall"], a["roc_auc"], a["pr_auc"], a["brier"]))
        tagged.unpersist()
    return rows
