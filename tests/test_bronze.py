"""Fidélité et traçabilité de Bronze, sur les deux chemins."""
import datetime as dt
import json

import pytest
from pyspark.sql import functions as F
from pyspark.sql import types as T

from spark.common import table
from spark.jobs import bronze_batch, stream
from spark.silver import SCHEMAS
from tests.test_silver import BASE

KAFKA = ("key binary, value binary, topic string, partition int, offset bigint, timestamp timestamp, "
         "timestampType int, headers array<struct<key:string,value:binary>>")
NOW = dt.datetime(2026, 12, 20, 10)


def message(offset, value, topic="tickets", key=1, headers=None):
    body = None if value is None else json.dumps(value, ensure_ascii=False).encode()
    return (json.dumps({"id": key}).encode(), body, f"supportai.support.{topic}", 0, offset, NOW, 0, headers)


def change(op, before=None, after=None):
    return {"op": op, "before": before, "after": after, "source": {"ts_ms": 1766224800000}}


def bronze(spark, name="cdc"):
    return spark.read.format("delta").load(table("bronze", name))


@pytest.fixture
def ingest(spark, lake, monkeypatch):
    monkeypatch.setattr(stream, "insert", lambda *a, **k: None)
    monkeypatch.setattr("spark.silver.run_suite", lambda *a, **k: [])     # rapport GX : testé dans test_silver

    def run(batch_id, *messages):
        batch = stream.as_received(spark.createDataFrame(list(messages), KAFKA)).persist()
        stream.Processor(spark).ingest(batch, batch_id, len(messages), 0)
        batch.unpersist()
    return run


def test_every_kafka_message_is_kept_as_received(spark, ingest):
    """Création, modification, suppression, tombstone et contenu illisible : cinq messages, cinq lignes."""
    after = {**BASE, "id": 1, "owner_id": 1001, "colonne_nouvelle": "é ✓"}
    sent = [message(0, change("c", after=after), headers=[("origine", b"\x00\xff")]),
            message(1, change("u", after, {**after, "status": "En cours", "updated_at": "2026-12-01T09:00:00Z"})),
            message(2, change("d", before=after)), message(3, None),
            (b"cle", b"pas du json", "supportai.support.tickets", 0, 4, NOW, 1, None)]
    ingest(0, *sent)
    kept = bronze(spark).orderBy("offset").collect()
    assert [r.offset for r in kept] == [0, 1, 2, 3, 4]
    for row, original in zip(kept, sent):
        assert (row.key.encode(), row.value and row.value.encode()) == (original[0], original[1])
        assert (row.topic, row.partition, row.kafka_timestamp, row.kafka_timestamp_type) == (
            original[2], original[3], NOW, original[6])
        assert row._source == "streaming" and row._ingested_at is not None and row._erased_at is None
    assert bytes(kept[0].headers[0].value) == b"\x00\xff"
    assert kept[0].event_ts == 1766224800000


def test_deletion_then_tombstone_leave_silver_consistent(spark, ingest):
    a, b = ({**BASE, "id": i, "owner_id": 1001} for i in (1, 2))
    ingest(0, message(0, change("c", after=a)), message(1, change("c", after=b), key=2))
    ingest(1, message(2, change("d", before=a)), message(3, None))
    assert [r.id for r in spark.read.format("delta").load(table("silver", "tickets")).collect()] == [2]
    assert bronze(spark).count() == 4


def test_new_columns_join_an_existing_bronze_table(spark, ingest):
    """Une table écrite avant l'ajout des en-têtes continue d'accepter les messages, sans rien perdre."""
    old = stream.as_received(spark.createDataFrame([message(0, change("c", after={**BASE, "id": 1}))], KAFKA))
    old.drop("headers", "kafka_timestamp_type").write.format("delta").save(table("bronze", "cdc"))
    ingest(0, message(1, change("c", after={**BASE, "id": 2}), key=2))
    rows = {r.offset: r for r in bronze(spark).collect()}
    assert len(rows) == 2 and rows[0].value and rows[0].kafka_timestamp_type is None
    assert rows[1].kafka_timestamp_type == 0


def test_export_can_be_rebuilt_from_bronze(spark, lake):
    """Types, valeurs vides et colonnes non déclarées survivent au passage en texte."""
    schema = T.StructType([T.StructField(c, T.LongType() if t == "bigint" else T.StringType())
                           for c, t in SCHEMAS["tickets"].items()]
                          + [T.StructField("montant", T.DoubleType()), T.StructField("prix", T.DecimalType(12, 3)),
                             T.StructField("vu_le", T.TimestampType()), T.StructField("actif", T.BooleanType()),
                             T.StructField("piece", T.BinaryType()), T.StructField("mots", T.ArrayType(T.StringType()))])
    from decimal import Decimal
    row = {**BASE, "id": 2**60, "owner_id": 1001, "created_at": "pas-une-date"}
    values = [row[c] for c in SCHEMAS["tickets"]]
    file = spark.createDataFrame([
        (*values, 0.1 + 0.2, Decimal("12.340"), dt.datetime(2026, 1, 2, 3, 4, 5, 678901), True, b"\x00\xfe", ["a", None]),
        (*[None] * len(values), None, None, None, None, None, None),
        (*["" if c == "title" else v for c, v in zip(SCHEMAS["tickets"], values)], 1e-300, None, None, False, b"", [])],
        schema)
    path = table("bronze", "tickets_batch")
    bronze_batch.as_received(file, "tickets").write.format("delta").save(path)
    back = bronze_batch.restored(spark.read.format("delta").load(path))
    assert back.schema == file.schema
    assert back.exceptAll(file).isEmpty() and file.exceptAll(back).isEmpty()


def test_missing_column_stops_the_batch(spark):
    with pytest.raises(ValueError, match="priority"):
        bronze_batch.as_received(spark.createDataFrame([(1,)], "id long"), "tickets")


def test_batch_reload_replaces_its_own_rows_only(spark, lake, tmp_path, monkeypatch):
    """Rejeu du même export : aucune copie ; ancien chargement sans schéma d'origine : conservé."""
    monkeypatch.setattr(bronze_batch, "SCHEMAS", {"feedbacks": SCHEMAS["feedbacks"]})
    monkeypatch.setattr(bronze_batch, "LANDING", str(tmp_path / "landing"))
    monkeypatch.setattr(bronze_batch, "session", lambda _: spark)
    monkeypatch.setattr("spark.common.insert", lambda *a, **k: None)
    columns = ", ".join(f"{c} string" for c in SCHEMAS["feedbacks"])
    path = table("bronze", "feedbacks_batch")
    old = [("9", "9", "9", "9", "4", "2026-01-01")]
    (spark.createDataFrame(old, columns).withColumn("_source", F.lit("batch")).withColumn("_file", F.lit("f"))
     .withColumn("_load_id", F.lit("ancien")).withColumn("_ingested_at", F.current_timestamp())
     .write.format("delta").partitionBy("_load_id").save(path))
    spark.createDataFrame([(1, 5), (2, 9)], "id long, rating long").selectExpr(
        "id", "id AS ticket_id", "id AS client_id", "id AS agent_id", "rating", "'2026-01-01' AS created_at"
    ).write.parquet(str(tmp_path / "landing/feedbacks.parquet"))
    (tmp_path / "landing/manifest.json").write_text("{}")
    bronze_batch.main()
    bronze_batch.main()
    rows = bronze(spark, "feedbacks_batch").collect()
    assert sorted(r.id for r in rows) == ["1", "2", "9"]
    assert {r.id: r._source_schema is None for r in rows} == {"1": False, "2": False, "9": True}
