"""Chemin temps réel : Kafka (Debezium) → Bronze → Silver → Gold, avec Spark Structured Streaming.

- Bronze conserve chaque message Kafka intact, avec sa partition et son offset ;
- le checkpoint reprend où le traitement s'est arrêté ; txnAppId/txnVersion empêchent Delta
  d'écrire deux fois un micro-lot rejoué, et le MERGE Silver est idempotent ;
- Gold est recalculé au plus toutes les GOLD_EVERY secondes, par le même code que le batch.
"""
import argparse
import os
import time
from datetime import datetime, timezone

from pyspark.sql import functions as F

from spark.common import CHECKPOINTS, exists, insert, job_run, lake_lock, session, table
from spark.gold import build
from spark.silver import SCHEMAS, forget, to_silver

GOLD_EVERY = int(os.environ.get("GOLD_EVERY", "60"))
COLUMNS = ["batch_id", "finished_at", "events", "rejected", "duplicates", "duration_ms",
           "lag_seconds", "backlog"]


class Processor:
    def __init__(self, spark):
        self.spark, self.last_gold, self.dirty = spark, 0.0, False

    def __call__(self, batch, batch_id: int) -> None:
        started = time.monotonic()
        batch = batch.persist()
        try:
            events = batch.count()
            with lake_lock():
                if events:
                    self.ingest(batch, batch_id, events, started)
                self.refresh_gold()
        finally:
            batch.unpersist()

    def ingest(self, batch, batch_id: int, events: int, started: float) -> None:
        (batch.write.format("delta").mode("append").option("txnAppId", "supportai-cdc-bronze")
         .option("txnVersion", batch_id).save(table("bronze", "cdc")))
        rejected = duplicates = 0
        for name, schema in SCHEMAS.items():
            rows = batch.filter(F.col("topic") == f"supportai.support.{name}")
            payload = rows.select(
                F.get_json_object("value", "$.op").alias("op"),
                F.from_json(F.get_json_object("value", "$.after"),
                            ", ".join(f"{c} string" for c in schema)).alias("after"),
                F.get_json_object("value", "$.before.id").cast("bigint").alias("before_id"),
                "_source", "_ingested_at")
            result = to_silver(
                payload.filter("op <> 'd'").select("after.*", "_source", "_ingested_at"),
                name, "streaming", html=events >= 20)
            rejected += result["rejected"]
            duplicates += result["duplicates"]
            deleted = payload.filter("op = 'd' AND before_id IS NOT NULL").select(
                F.col("before_id").alias("id")).distinct()
            if not deleted.isEmpty():
                forget(self.spark, deleted, name)
        latest = batch.agg(F.max("event_ts")).first()[0]
        lag = max(0.0, datetime.now(timezone.utc).timestamp() - latest / 1000) if latest else None
        insert("monitoring.stream_batches", COLUMNS, [(
            batch_id, datetime.now(timezone.utc), events, rejected, duplicates,
            int((time.monotonic() - started) * 1000), lag, self.backlog())])
        self.dirty = True
        print(f"micro-lot {batch_id} : {events} événements, {rejected} rejetés, "
              f"{duplicates} versions intermédiaires, retard {lag or 0:.1f} s", flush=True)

    def backlog(self) -> int | None:
        path = table("silver", "tickets")
        if not exists(self.spark, path):
            return None
        return (self.spark.read.format("delta").load(path)
                .filter(F.col("status").isin("Ouvert", "En cours")).count())

    def refresh_gold(self) -> None:
        ready = all(exists(self.spark, table("silver", n)) for n in SCHEMAS)
        if not self.dirty or not ready or time.monotonic() - self.last_gold < GOLD_EVERY:
            return
        with job_run("gold_streaming") as report:
            report["rows"] = build(self.spark)
            score_if_possible(self.spark)
        self.last_gold, self.dirty = time.monotonic(), False


def score_if_possible(spark) -> None:
    from ml.predict import model_available, score

    if model_available():
        score(spark)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true",
                        help="traite ce qui est disponible puis s'arrête (utilisé par Airflow)")
    args = parser.parse_args()
    spark = session("stream")
    messages = (
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribePattern", r"supportai\.support\..*")
        .option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", 20_000)
        .load()
        .select(F.col("key").cast("string"), F.col("value").cast("string"), "topic", "partition",
                "offset", F.col("timestamp").alias("kafka_timestamp"),
                F.get_json_object(F.col("value").cast("string"), "$.source.ts_ms")
                .cast("bigint").alias("event_ts"),
                F.lit("streaming").alias("_source"), F.current_timestamp().alias("_ingested_at"))
        .filter("value IS NOT NULL"))
    writer = (messages.writeStream.foreachBatch(Processor(spark))
              .option("checkpointLocation", f"{CHECKPOINTS}/cdc"))
    writer = writer.trigger(availableNow=True) if args.once else writer.trigger(
        processingTime="10 seconds")
    writer.start().awaitTermination()


if __name__ == "__main__":
    main()
