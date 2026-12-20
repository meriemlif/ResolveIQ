"""Prévision et dérive : aucune donnée postérieure à l'origine, PSI et choix conformes."""
from datetime import datetime, timedelta, timezone

import pytest
from pyspark.sql import functions as F

from ml import drift, forecast

START = datetime(2026, 1, 5, tzinfo=timezone.utc)


def volumes(spark, changed_after=None):
    rows = []
    for i in range(24 * 45):
        h = START + timedelta(hours=i)
        rows.append((h, 999.0 if changed_after and h >= changed_after else float(i % 24 + h.weekday())))
    return spark.createDataFrame(rows, "h timestamp, n double")


def test_forecast_inputs_never_use_the_future(spark):
    origin = START + timedelta(days=35)
    inputs = lambda hours: [r.asDict() for r in forecast.frame(spark, hours).filter(
        F.col("origin") == F.lit(origin)).drop("actual").orderBy("target").collect()]
    normal, altered = inputs(volumes(spark)), inputs(volumes(spark, changed_after=origin))
    assert len(normal) == 168
    assert normal == altered


def test_last_origin_has_no_known_outcome(spark):
    data = forecast.frame(spark, volumes(spark))
    last = data.filter(F.col("origin") == F.lit(START + timedelta(days=45)))
    assert last.count() == 168 and last.filter("actual IS NOT NULL").count() == 0


def test_baseline_is_kept_unless_beaten():
    assert forecast.choose({forecast.WEEK: .30, forecast.MONTH: .25, forecast.POISSON: .25}) == forecast.MONTH
    assert forecast.choose({forecast.WEEK: .30, forecast.MONTH: .25, forecast.POISSON: .20}) == forecast.POISSON


def test_psi():
    same = {"a": 500, "b": 500}
    assert drift.psi(same, same) == pytest.approx(0, abs=1e-12)
    assert drift.psi(same, {"a": 800, "b": 200}) == pytest.approx(.416, abs=.005)
    assert drift.psi(same, {"a": 1000}) > 1            # une classe disparue reste calculable
    assert [drift.severity(x, .1, .25) for x in (.05, .1, .3)] == ["stable", "a_surveiller", "derive"]
