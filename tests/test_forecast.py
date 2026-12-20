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


def test_baseline_is_kept_unless_clearly_beaten():
    f = forecast
    assert f.choose({f.WEEK: .30, f.MONTH: .25, f.POISSON: .247}) == f.MONTH
    assert f.choose({f.WEEK: .30, f.MONTH: .25, f.POISSON: .20}) == f.POISSON


def test_method_is_chosen_per_horizon_on_validation_only():
    f, rows = forecast, []
    for grain in ("heure", "jour"):
        for h in f.HORIZONS:
            good = f.POISSON if h == f.HORIZONS[0] else f.MONTH
            for jeu in ("validation 1", "validation 2", "test"):
                for name in (f.MONTH, f.POISSON):
                    # Sur le test, l'ordre est inversé : il ne doit avoir aucune influence.
                    wape = .1 if (name == good) == (jeu != "test") else .3
                    rows.append((jeu, name, grain, h, 1, 1, wape))
    chosen = f.select(rows)
    assert chosen["jour", "J+1"] == f.POISSON and chosen["jour", "J+4 à J+7"] == f.MONTH


def test_psi():
    same = {"a": 500, "b": 500}
    assert drift.psi(same, same) == pytest.approx(0, abs=1e-12)
    assert drift.psi(same, {"a": 800, "b": 200}) == pytest.approx(.416, abs=.005)
    assert drift.psi(same, {"a": 1000}) > 1            # une classe disparue reste calculable
    assert [drift.severity(x, .1, .25) for x in (.05, .1, .3)] == ["stable", "a_surveiller", "derive"]
