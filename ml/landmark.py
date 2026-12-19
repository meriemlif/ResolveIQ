"""Risque ACTUALISÉ : probabilité de dépassement sachant que le ticket est encore ouvert.

Méthode des « landmarks » (analyse de survie) : chaque ticket d'apprentissage est photographié à
0, 10, … 90 % de son délai, tant qu'il n'est pas résolu. Une régression logistique MLlib apprend
la suite à partir du risque initial, du délai consommé et de la prise en charge. Les risques
initiaux viennent de modèles qui n'ont pas vu ces tickets (hors échantillon).
"""
from pyspark.ml.classification import LogisticRegression
from pyspark.ml.feature import VectorAssembler
from pyspark.sql import functions as F

from decision.priority import LANDMARK
from ml.evaluation import curve, rates


def snapshots(pred, facts):
    """Une ligne par ticket et par palier du délai où il est encore ouvert."""
    rows = pred.select("ticket_id", "label", "score").join(facts.select(
        "ticket_id", "initial_priority", "sla_hours", "first_taken_at", "first_resolved_at",
        F.unix_timestamp("created_at").alias("t0")), "ticket_id")
    rows = (rows.withColumn("ecoule", F.explode(F.array(*[F.lit(i / 10) for i in range(10)])))
            .withColumn("at", F.col("t0") + F.col("ecoule") * F.col("sla_hours") * 3600)
            .filter("first_resolved_at IS NULL OR unix_timestamp(first_resolved_at) > at"))
    return (rows.selectExpr(
        "ticket_id", "label", "initial_priority", "score", "ecoule", "ecoule * ecoule AS ecoule2",
        "ln(greatest(least(score, 1 - 1e-6), 1e-6) / (1 - greatest(least(score, 1 - 1e-6), 1e-6)))"
        " AS logit",
        "cast(coalesce(unix_timestamp(first_taken_at) <= at, false) AS double) AS pris",
        "cast(initial_priority = 'Normale' AS double) AS normale",
        "cast(initial_priority = 'Élevée' AS double) AS elevee")
        .selectExpr("*", "pris * ecoule AS pris_ecoule", "logit * ecoule AS logit_ecoule",
                    "logit * pris AS logit_pris", "normale * ecoule AS normale_ecoule",
                    "normale * pris AS normale_pris", "elevee * ecoule AS elevee_ecoule",
                    "elevee * pris AS elevee_pris"))


def assemble(rows):
    return VectorAssembler(inputCols=LANDMARK, outputCol="features").transform(rows)


def fit(rows):
    return LogisticRegression(labelCol="label", maxIter=100, regParam=1e-6).fit(assemble(rows))


def parameters(model, rows, conf: dict) -> dict:
    """Coefficients et seuils des niveaux d'urgence, déduits d'objectifs métier explicites."""
    from pyspark.ml.functions import vector_to_array

    points = curve(model.transform(assemble(rows)).select(
        "label", vector_to_array("probability")[1].alias("score")))
    high = next((p["seuil"] for p in points if p["vp"] + p["fp"]
                 and rates(p)["precision"] >= conf["precision_target"]), 1.0)
    watch = max((p["seuil"] for p in points if rates(p)["recall"] >= conf["recall_target"]),
                default=0.0)
    return {"features": LANDMARK, "coefficients": [float(c) for c in model.coefficients],
            "intercept": float(model.intercept), "seuil_eleve": high,
            "seuil_surveillance": min(watch, high)}
