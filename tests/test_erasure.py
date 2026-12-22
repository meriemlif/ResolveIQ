"""Effacement d'une personne fictive, dans un lakehouse jetable : aucune donnée existante n'est touchée."""
from pathlib import Path

import pyarrow.parquet as pq
import pytest
from pyspark.sql import functions as F

from spark import common, erasure
from spark.common import table
from spark.jobs import bronze_batch, erase
from spark.silver import SCHEMAS, mask_quarantine, to_silver
from tests.test_bronze import change, ingest, message  # noqa: F401
from tests.test_silver import BASE, raw

SECRET = "TEXTE-CONFIDENTIEL-FICTIF"
LEFT, KEPT = "777001", "888002"      # client effacé, client témoin
ROWS = [dict(BASE, id="1", owner_id=LEFT, description=SECRET), dict(BASE, id="2", owner_id=KEPT, description="témoin"),
        dict(BASE, id="3", owner_id=LEFT, description=SECRET, category="Inconnue"),    # rejeté
        dict(BASE, id=None, owner_id=LEFT, description=SECRET)]                        # rejeté, sans identifiant


def load(spark, name, rows):
    schema = SCHEMAS[name]
    df = spark.createDataFrame([tuple(r[c] for c in schema) for r in rows], ", ".join(f"{c} string" for c in schema))
    received = erasure.without_erased(bronze_batch.as_received(df, name), name).withColumn(
        "_source", F.lit("batch")).withColumn("_ingested_at", F.current_timestamp())
    received.write.format("delta").mode("overwrite").save(table("bronze", f"{name}_batch"))
    return to_silver(spark.read.format("delta").load(table("bronze", f"{name}_batch")), name, "batch", already_checked=True)


def batch(spark):
    load(spark, "tickets", ROWS)
    load(spark, "ticket_events", [dict(id=str(i), ticket_id=t, actor_id=a, action="créé", detail=None,
                                       created_at="2026-12-01T08:00:00Z") for i, (t, a) in enumerate(
                                           [("1", LEFT), ("2", KEPT), ("3", LEFT)])])
    load(spark, "feedbacks", [dict(id=t, ticket_id=t, client_id=c, agent_id="1", rating=n,
                                   created_at="2026-12-02T08:00:00Z")
                              for t, c, n in (("1", LEFT, "9"), ("2", KEPT, "4"))])


def files_holding(*needles):
    """Cherche dans TOUS les fichiers Parquet présents sur le disque, anciennes versions comprises."""
    hits = []
    for path in Path(common.LAKE).glob("**/*.parquet"):
        if "_delta_log" not in path.parts and any(n in str(pq.read_table(path).to_pylist()) for n in needles):
            hits.append(str(path.relative_to(common.LAKE)))
    return hits


@pytest.fixture
def filled(spark, ingest):  # noqa: F811
    batch(spark)
    ticket = {**ROWS[0], "id": 1, "owner_id": int(LEFT)}
    ingest(0, message(0, change("u", ticket, {**ticket, "status": "En cours", "updated_at": "2026-12-03T00:00:00Z"})),
           message(1, change("c", after={**ROWS[1], "id": 5, "owner_id": int(KEPT)}), key=5))
    spark.createDataFrame([(1, .7), (2, .2)], "ticket_id long, score double").write.format("delta").save(
        table("gold", "fact_predictions"))
    return ingest


def test_dry_run_changes_nothing(spark, filled):
    found = erase.erase(spark, LEFT, apply=False)
    assert found["bronze.tickets_batch"] == 3 and found["bronze.cdc"] == 1 and found["silver.quarantine"] == 3
    assert not common.exists(spark, table("silver", "effacements")) and files_holding(SECRET, LEFT)


def test_person_disappears_from_every_layer_and_every_file(spark, filled):
    key = spark.range(1).select(erasure.pseudonym(F.lit(LEFT))).first()[0]
    assert files_holding(SECRET) and files_holding(key)
    found = erase.erase(spark, LEFT, apply=True)
    assert found == {"bronze.cdc": 1, "bronze.feedbacks_batch": 1, "bronze.ticket_events_batch": 2,
                     "bronze.tickets_batch": 3, "gold.fact_predictions": 1, "silver.feedbacks": 0,
                     "silver.quarantine": 3, "silver.ticket_events": 2, "silver.tickets": 1}
    assert files_holding(SECRET, LEFT) == []
    assert all("effacements" in p for p in files_holding(key))      # seul le registre garde le pseudonyme
    read = lambda layer, name: spark.read.format("delta").load(table(layer, name))
    assert [r.offset for r in read("bronze", "cdc").orderBy("offset").collect()] == [0, 1]   # position conservée
    assert sorted(r.id for r in read("silver", "tickets").collect()) == [2, 5]               # témoin intact
    assert [r.ticket_id for r in read("gold", "fact_predictions").collect()] == [2]
    assert sum(erase.erase(spark, LEFT, apply=False).values()) == 0


def test_replaying_the_sources_does_not_bring_the_person_back(spark, filled):
    erase.erase(spark, LEFT, apply=True)
    ticket = {**ROWS[0], "id": 1, "owner_id": int(LEFT)}
    batch(spark)                                                    # même export
    filled(1, message(2, change("d", before=ticket)),                # suppression : contient l'ancienne ligne entière
           message(3, change("c", after={**ticket, "id": 9}), key=9),                       # ticket antérieur, tardif
           message(4, change("c", after={**ticket, "id": 10, "description": "nouvelle demande",
                                         "created_at": "2099-01-01T00:00:00Z"}), key=10))    # le client revient
    assert files_holding(SECRET) == []
    rows = {r.offset: r for r in spark.read.format("delta").load(table("bronze", "cdc")).collect()}
    assert len(rows) == 5 and rows[2].value is None and rows[2]._erased_at and rows[3].value is None
    assert rows[4].value is not None
    assert sorted(r.id for r in spark.read.format("delta").load(table("silver", "tickets")).collect()) == [2, 5, 10]


def test_quarantine_holds_no_identifier_nor_text(spark, lake):
    bad = raw(spark, {"id": "2", "category": "Inconnue", "owner_id": LEFT, "description": SECRET})
    assert to_silver(bad, "tickets", "batch", html=False)["rejected"] == 1
    path = table("silver", "quarantine")
    row = spark.read.format("delta").load(path).first()
    assert LEFT not in row._raw and SECRET not in row._raw and '"category":"Inconnue"' in row._raw
    assert f"[{len(SECRET)} caractères]" in row._raw and row.record_id == "2"
    # Ligne écrite avant le masquage : corrigée sur place, une seule fois, et le rejeu n'en crée pas une autre.
    clear = spark.createDataFrame([(row.reject_key, f'{{"id":"2","category":"Inconnue","owner_id":"{LEFT}"}}')],
                                  "reject_key string, _raw string")
    from delta.tables import DeltaTable
    (DeltaTable.forPath(spark, path).alias("t").merge(clear.alias("s"), "t.reject_key = s.reject_key")
     .whenMatchedUpdate(set={"_raw": "s._raw"}).execute())
    mask_quarantine(spark)
    first = spark.read.format("delta").load(path).first()._raw
    mask_quarantine(spark)
    to_silver(bad, "tickets", "batch", html=False)
    rows = spark.read.format("delta").load(path).collect()
    assert len(rows) == 1 and rows[0]._raw == first and LEFT not in first
