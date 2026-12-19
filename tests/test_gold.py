"""Définitions métier et absence de fuite, vérifiées sur un historique généré."""
import time

import pytest
from pyspark.sql import functions as F

from data_generator.generate_history import build
from spark import gold
from spark.common import table
from spark.silver import SCHEMAS, to_silver

NOW = time.time()


def load(spark, tables):
    for name, schema in SCHEMAS.items():
        frame = tables[name].astype(object).where(tables[name].notna(), None)
        rows = [tuple(None if v is None else str(v) for v in r)
                for r in frame[list(schema)].itertuples(index=False)]
        raw = (spark.createDataFrame(rows, ", ".join(f"{c} string" for c in schema))
               .withColumn("_source", F.lit("batch")).withColumn("_ingested_at", F.current_timestamp()))
        to_silver(raw, name, "batch", already_checked=True)
        raw.write.format("delta").mode("overwrite").save(table("bronze", f"{name}_batch"))
    return gold.build_tables(spark)


@pytest.fixture
def tables():
    return build(2500, 7, NOW, 60)


def test_sla_definition_and_cube_totals(spark, lake, tables):
    assert load(spark, tables) == 2500
    facts = spark.table("fact_tickets")
    assert facts.filter("sla_breached = 0 AND first_resolved_at > sla_due_at").isEmpty()
    assert facts.filter("sla_breached = 1 AND first_resolved_at <= sla_due_at").isEmpty()
    assert facts.filter("sla_breached IS NULL AND (first_resolved_at IS NOT NULL "
                        "OR sla_due_at < current_timestamp())").isEmpty()
    gold.aggregates(spark)
    total = spark.sql("SELECT tickets, depassements_sla FROM cube_tickets WHERE niveau = 7").collect()
    detail = spark.sql("SELECT sum(tickets) t, sum(depassements_sla) d FROM cube_tickets WHERE niveau = 0").first()
    assert len(total) == 1 and total[0].tickets == detail.t == 2500
    assert total[0].depassements_sla == detail.d


def test_features_do_not_see_the_future(spark, lake, tables, tmp_path, monkeypatch):
    """Retirer tout ce qui suit une date T ne doit rien changer aux variables d'avant T."""
    import spark.common as common

    columns = ["ticket_id", "open_tickets", "arrivals_24h", "net_load_24h", "recent_breach_rate"]
    cut = sorted(tables["tickets"]["created_at"])[1500]
    load(spark, tables)
    full = {r[0]: r[1:] for r in spark.table("ml_features")
            .filter(F.col("created_at") < F.lit(cut).cast("timestamp")).select(columns).collect()}

    monkeypatch.setattr(common, "LAKE", str(tmp_path / "coupe"))
    past = {n: f[f["created_at"] < cut].copy() for n, f in tables.items()}
    t = past["tickets"]
    for column in ("resolved_at", "closed_at"):
        t.loc[t[column] >= cut, column] = None
    load(spark, past)
    seen = {r[0]: r[1:] for r in spark.table("ml_features").select(columns).collect()}
    assert len(full) == 1500 and full == seen
