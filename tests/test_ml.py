"""Mesures d'évaluation et cohérence entre Spark et l'API."""
from datetime import datetime, timedelta

import numpy as np
import pytest

from decision.priority import updated_risk
from ml import landmark
from ml.evaluation import at_k, calibration, curve, rates, segments, thresholds

T0 = datetime(2026, 3, 2)


@pytest.fixture(scope="module")
def predictions(spark):
    rng = np.random.default_rng(0)
    n = 1200
    score = rng.beta(2, 3, n)
    label = (rng.random(n) < score).astype(float)      # parfaitement calibré par construction
    rows = [(i, "Livraison" if i % 2 else "Retour", ("Basse", "Normale", "Élevée")[i % 3],
             T0 + timedelta(days=i % 10), float(label[i]), float(score[i])) for i in range(n)]
    return spark.createDataFrame(rows, "ticket_id long, category string, initial_priority string, "
                                       "created_at timestamp, label double, score double").persist()


def test_curve_matches_direct_counting(predictions):
    frame, points = predictions.toPandas(), curve(predictions)
    assert len(points) == 101
    for t in (0, .25, .5, .99):
        flag, label = frame.score >= t, frame.label == 1
        p = points[round(t * 100)]
        assert (p["vp"], p["fp"], p["fn"], p["vn"]) == (
            (flag & label).sum(), (flag & ~label).sum(), (~flag & label).sum(), (~flag & ~label).sum())


def test_threshold_strategies_reach_their_goal(predictions):
    points = curve(predictions)
    goal = {"recall_target": .9, "precision_target": .7, "daily_capacity": 20,
            "cost_false_negative": 3, "cost_false_positive": 1}
    chosen = thresholds(points, 10, goal)
    at = {k: points[round(v * 100)] for k, v in chosen.items()}
    assert rates(at["rappel"])["recall"] >= .9 and rates(at["precision"])["precision"] >= .7
    assert (at["capacite"]["vp"] + at["capacite"]["fp"]) / 10 <= 20
    assert chosen["cout"] == pytest.approx(.25, abs=.08)     # théorie : coût FP / (coût FP + coût FN)
    assert rates(at["f1"])["f1"] == max(rates(p)["f1"] for p in points)


def test_calibration_and_ranking(predictions):
    rows = calibration(predictions)
    assert sum(r[1] for r in rows) == 1200
    assert all(abs(s - o) < .15 for _, n, s, o in rows if n > 80)
    best = at_k(predictions, 10)
    assert best["lift_k"] > 1.5 and best["precision_k"] > best["recall_k"]
    assert sum(s[2] for s in segments(predictions, .5) if s[0] == "Catégorie") == 1200


def test_spark_and_api_compute_the_same_updated_risk(spark, predictions):
    """Le risque affiché par l'API doit être exactement celui du modèle entraîné par Spark."""
    from pyspark.ml.functions import vector_to_array
    from pyspark.sql import functions as F

    facts = predictions.select(
        "ticket_id", "initial_priority", "created_at", F.lit(24).alias("sla_hours"),
        F.expr("created_at + make_interval(0,0,0,0, cast(2 + ticket_id % 40 AS int))").alias("first_resolved_at"),
        F.expr("created_at + make_interval(0,0,0,0, cast(1 + ticket_id % 9 AS int))").alias("first_taken_at"))
    rows = landmark.snapshots(predictions, facts).persist()
    assert rows.filter("pris = 1 AND ecoule = 0").isEmpty()
    model = landmark.fit(rows)
    parameters = {"coefficients": [float(c) for c in model.coefficients], "intercept": float(model.intercept)}
    frame = (model.transform(landmark.assemble(rows))
             .withColumn("p", vector_to_array("probability")[1]).limit(500).toPandas())
    mine = updated_risk(parameters, frame.score, frame.ecoule, frame.pris, frame.initial_priority)
    assert np.allclose(mine, frame.p, atol=1e-9)
