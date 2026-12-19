from pyspark.sql import functions as F

from quality.rules import rules
from quality.validate import run_suite
from spark.common import table
from spark.silver import META, SCHEMAS, forget, to_silver, typed

BASE = dict(id="1", title="Colis", description="texte libre", status="Ouvert", category="Livraison",
            priority="Normale", channel="web", owner_id="1001", assigned_to_id=None,
            resolved_by_id=None, created_at="2026-12-01T08:00:00.000Z", resolved_at=None,
            closed_at=None, updated_at="2026-12-01T08:00:00.000Z")


def raw(spark, *changes, source="batch"):
    schema = ", ".join(f"{c} string" for c in SCHEMAS["tickets"])
    rows = [tuple({**BASE, **c}[k] for k in SCHEMAS["tickets"]) for c in changes]
    return (spark.createDataFrame(rows, schema).withColumn("_source", F.lit(source))
            .withColumn("_ingested_at", F.current_timestamp()))


def silver(spark, name="tickets"):
    return spark.read.format("delta").load(table("silver", name))


def test_invalid_rows_are_quarantined_with_reason(spark, lake):
    result = to_silver(raw(
        spark, {}, {"id": "2", "category": "Inconnue"}, {"id": None},
        {"id": "4", "resolved_at": "2019-01-01T00:00:00Z"}, {"id": "5", "created_at": "pas-une-date"},
        {"id": "6", "category": "  LIVRAISON"}, {"id": "7", "channel": None}),
        "tickets", "batch", html=False)
    assert result == {"received": 7, "rejected": 4, "duplicates": 0, "merged": 3}
    assert {r.id: (r.category, r.channel) for r in silver(spark).collect()} == {
        1: ("Livraison", "web"), 6: ("Livraison", "web"), 7: ("Livraison", "inconnu")}
    reasons = {r.record_id: r._reasons for r in silver(spark, "quarantine").collect()}
    assert reasons["2"] == ["category_autorise"] and reasons["4"] == ["delai_non_negatif"]
    assert reasons["5"] == ["created_at_present"] and reasons[None] == ["id_present"]


def test_replay_is_idempotent_and_late_version_is_ignored(spark, lake):
    old = raw(spark, {}, {})
    new = raw(spark, {"status": "En cours", "updated_at": "2026-12-01T09:00:00Z"}, source="streaming")
    assert to_silver(old, "tickets", "batch", html=False)["duplicates"] == 1
    for lot in (new, new, old):          # rejeu du flux, puis du batch plus ancien
        to_silver(lot, "tickets", "x", html=False)
    rows = silver(spark).collect()
    assert len(rows) == 1 and rows[0].status == "En cours" and rows[0]._source == "streaming"


def test_silver_holds_no_free_text_nor_client_id(spark, lake):
    to_silver(raw(spark, {}), "tickets", "batch", html=False)
    row = silver(spark).first().asDict()
    assert not {"title", "description", "owner_id"} & set(row)
    assert len(row["client_key"]) == 64 and "1001" not in row["client_key"][:4]


def test_deletion_reaches_silver(spark, lake):
    to_silver(raw(spark, {}, {"id": "2"}), "tickets", "batch", html=False)
    forget(spark, spark.createDataFrame([(1,)], "id bigint"), "tickets")
    assert [r.id for r in silver(spark).collect()] == [2]


def test_great_expectations_and_quarantine_count_the_same_rows(spark):
    df = typed(raw(spark, {}, {"id": "2", "category": "Inconnue"}, {"id": "3", "priority": "URGENT"},
                   {"id": None}, {"id": "5", "resolved_at": "2019-01-01T00:00:00Z"},
                   {"id": "6", "status": "Perdu"}), "tickets").drop("_raw", *META)
    measured = {r["expectation"]: r["unexpected"] for r in run_suite(df, "tickets", "x", html=False)}
    for rule in rules("tickets"):
        if rule.valid_sql:
            assert measured[rule.name] == df.filter(~F.expr(rule.valid_sql)).count(), rule.name


def test_every_rule_is_evaluated_including_uniqueness(spark):
    df = typed(raw(spark, {}, {}, {"id": "2"}), "tickets").drop("_raw", *META)
    measured = {r["expectation"]: r for r in run_suite(df, "tickets", "x", html=False)}
    assert set(measured) == {r.name for r in rules("tickets")} | {"schema_respecte"}
    assert measured["id_unique"]["unexpected"] == 2 and not measured["id_unique"]["success"]
