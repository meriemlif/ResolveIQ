"""Chemin temps réel : Kafka (Debezium) → Bronze → Silver → Gold, avec Spark Structured Streaming.

- Bronze conserve chaque message Kafka intact, avec sa clé, ses en-têtes, sa partition et son offset ;
  un message sans contenu (tombstone) est conservé aussi, mais ne produit rien dans Silver ;
- le checkpoint reprend où le traitement s'est arrêté ; txnAppId/txnVersion empêchent Delta
  d'écrire deux fois un micro-lot rejoué, et le MERGE Silver est idempotent ;
- les faits, variables, KPI globaux et scores suivent chaque micro-lot ; le cube, les dimensions
  et les agrégats détaillés sont recalculés toutes les GOLD_FULL_EVERY secondes. Le code est
  celui du batch dans les deux cas ;
- Spark et Delta gardent environ 25 Mo de plans par passage, même caches vidés. Le processus est
  donc renouvelé quand la mémoire Java encore occupée après nettoyage dépasse STREAM_HEAP_LIMIT,
  ou quand le conteneur approche de sa limite. Le contrôle a lieu au repos et au début de chaque
  micro-lot, avant toute écriture : sous activité soutenue, les lots se suivent sans pause. Le
  checkpoint rejoue ensuite ce lot en entier.
"""
import argparse
import gc
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import psycopg2
from pyspark.errors import StreamingQueryException
from pyspark.sql import functions as F

from spark.common import CHECKPOINTS, connect, exists, insert, job_run, lake_lock, session, table
from spark.erasure import mask_messages
from spark.gold import build, build_live
from spark.silver import SCHEMAS, forget, to_silver

GOLD_FULL_EVERY = int(os.environ.get("GOLD_FULL_EVERY", "600"))
HEAP_LIMIT = float(os.environ.get("STREAM_HEAP_LIMIT", "0.55"))
CONTAINER_LIMIT = 0.88
HEAP_CHECK_EVERY = 60
RENEW = 75   # code de sortie : arrêt volontaire, à relancer aussitôt
COLUMNS = ["batch_id", "finished_at", "events", "rejected", "duplicates", "duration_ms",
           "lag_seconds", "backlog"]


class RenewalNeeded(Exception):
    """Arrête la requête avant que le micro-lot courant n'ait écrit quoi que ce soit."""


class MemoryGuard:
    """Mesure la mémoire au plus une fois par HEAP_CHECK_EVERY et retient si un renouvellement s'impose."""

    def __init__(self, spark):
        self.spark, self.checked, self.last, self.exceeded = spark, time.monotonic(), {}, False

    def check(self) -> bool:
        if not self.exceeded and time.monotonic() - self.checked >= HEAP_CHECK_EVERY:
            heap, total = heap_share(self.spark), container_share()
            self.checked, self.last = time.monotonic(), {"tas": round(heap, 3), "conteneur": round(total, 3)}
            self.exceeded = heap >= HEAP_LIMIT or total >= CONTAINER_LIMIT
        return self.exceeded


class Processor:
    def __init__(self, spark, guard: MemoryGuard | None = None):
        self.guard = guard
        # Premier calcul complet différé : le batch vient de le faire au démarrage.
        self.spark, self.last_full = spark, time.monotonic()
        self.dirty = self.stale = False

    def __call__(self, batch, batch_id: int) -> None:
        if self.guard and self.guard.check():
            raise RenewalNeeded(f"micro-lot {batch_id} reporté au prochain processus")
        started = time.monotonic()
        batch = batch.persist()
        try:
            events = batch.count()
            with lake_lock():
                if events:
                    self.ingest(batch, batch_id, events, started)
                self.refresh_gold()
        finally:
            batch.unpersist(blocking=True)

    def ingest(self, batch, batch_id: int, events: int, started: float) -> None:
        batch = mask_messages(batch)
        (batch.write.format("delta").mode("append").option("mergeSchema", "true").option("txnAppId", "supportai-cdc-bronze")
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
        self.dirty = self.stale = True
        print(f"micro-lot {batch_id} : {events} événements, {rejected} rejetés, "
              f"{duplicates} versions intermédiaires, retard {lag or 0:.1f} s", flush=True)

    def backlog(self) -> int | None:
        path = table("silver", "tickets")
        if not exists(self.spark, path):
            return None
        return (self.spark.read.format("delta").load(path)
                .filter(F.col("status").isin("Ouvert", "En cours")).count())

    def refresh_gold(self) -> None:
        if not all(exists(self.spark, table("silver", n)) for n in SCHEMAS):
            return
        never = not exists(self.spark, table("gold", "cube_tickets"))
        if self.stale and (never or time.monotonic() - self.last_full >= GOLD_FULL_EVERY):
            self.run("gold_streaming_complet", build)
            self.last_full, self.stale, self.dirty = time.monotonic(), False, False
        elif self.dirty:
            self.run("gold_streaming", build_live)
            self.dirty = False

    def run(self, name: str, builder) -> None:
        with job_run(name) as report:
            report["rows"] = builder(self.spark)
            score_if_possible(self.spark)


def score_if_possible(spark) -> None:
    from ml.predict import model_available, score

    if model_available():
        score(spark)


def as_received(messages):
    """Message Kafka complet, tel que reçu, plus l'heure d'ingestion."""
    value = F.col("value").cast("string")
    return messages.select(
        F.col("key").cast("string"), value.alias("value"), "headers", "topic", "partition", "offset",
        F.col("timestamp").alias("kafka_timestamp"), F.col("timestampType").alias("kafka_timestamp_type"),
        F.get_json_object(value, "$.source.ts_ms").cast("bigint").alias("event_ts"),
        F.lit("streaming").alias("_source"), F.current_timestamp().alias("_ingested_at"))


def kafka_position(query) -> dict:
    """Positions lues dans Kafka par la requête : preuve mesurée que le bus répond."""
    progress = query.lastProgress
    if not progress or not progress.get("sources"):
        return {}
    source = progress["sources"][0]
    total = lambda offsets: sum(n for parts in (json.loads(offsets) if isinstance(offsets, str) else offsets
                                                or {}).values() for n in parts.values())
    return {"lu_le": progress["timestamp"], "position": total(source.get("endOffset")),
            "dernier": total(source.get("latestOffset")), "sujets": len(source.get("endOffset") or {})}


def heartbeat(started: datetime, query, memory: dict) -> None:
    """Distingue un flux actif sans événement d'un flux arrêté, et publie ce que Spark mesure."""
    try:
        detail = json.dumps({"kafka": kafka_position(query), "memoire": memory})
    except (KeyError, TypeError, ValueError, AttributeError):
        detail = "{}"
    try:
        with connect() as cnx, cnx.cursor() as cur:
            cur.execute("""INSERT INTO monitoring.heartbeats VALUES ('streaming', now(), %s, %s)
                           ON CONFLICT (component) DO UPDATE SET beat_at = excluded.beat_at,
                           started_at = excluded.started_at, detail = excluded.detail""", (started, detail))
    except psycopg2.Error as error:   # le témoin ne doit jamais arrêter le flux
        print(f"témoin de vie non écrit : {error}", flush=True)


def heap_share(spark) -> float:
    """Part de la mémoire Java maximale encore occupée après un ramasse-miettes complet."""
    gc.collect()   # libère d'abord les références Python vers des objets Java
    spark._jvm.System.gc()
    runtime = spark._jvm.java.lang.Runtime.getRuntime()
    return (runtime.totalMemory() - runtime.freeMemory()) / runtime.maxMemory()


def container_share() -> float:
    """Part de la mémoire du conteneur réellement occupée, JVM et Python compris (hors cache disque)."""
    try:
        limit = Path("/sys/fs/cgroup/memory.max").read_text().strip()
        stat = dict(line.split() for line in Path("/sys/fs/cgroup/memory.stat").read_text().splitlines())
        return 0.0 if limit == "max" else int(stat["anon"]) / int(limit)
    except (OSError, KeyError, ValueError):
        return 0.0      # hors conteneur : seul le tas Java est surveillé


def supervise() -> int:
    """Relance le traitement après un renouvellement ; toute autre sortie est transmise telle quelle."""
    child = None

    def stop(signum, _frame):
        if child:
            child.terminate()
        raise SystemExit(128 + signum)

    signal.signal(signal.SIGTERM, stop)
    while True:
        child = subprocess.Popen([sys.executable, "-m", "spark.jobs.stream", "--worker"])
        code = child.wait()
        if code != RENEW:
            return code if code >= 0 else 128 - code


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true",
                        help="traite ce qui est disponible puis s'arrête (rattrapage ponctuel, à la main)")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not (args.once or args.worker):
        raise SystemExit(supervise())
    spark = session("stream")
    messages = as_received(
        spark.readStream.format("kafka")
        .option("kafka.bootstrap.servers", os.environ.get("KAFKA_BOOTSTRAP", "kafka:9092"))
        .option("subscribePattern", r"supportai\.support\..*")
        .option("startingOffsets", "earliest").option("maxOffsetsPerTrigger", 20_000)
        .option("includeHeaders", "true").load())
    guard = None if args.once else MemoryGuard(spark)
    writer = (messages.writeStream.foreachBatch(Processor(spark, guard))
              .option("checkpointLocation", f"{CHECKPOINTS}/cdc"))
    writer = writer.trigger(availableNow=True) if args.once else writer.trigger(
        processingTime="10 seconds")
    query, started = writer.start(), datetime.now(timezone.utc)
    if args.once:
        query.awaitTermination()
        return
    beat = 0.0
    try:
        while not query.awaitTermination(3):
            if time.monotonic() - beat >= 30:
                heartbeat(started, query, guard.last)
                beat = time.monotonic()
            if not query.status["isTriggerActive"] and guard.check():
                query.stop()
                break
    except StreamingQueryException:
        if not guard.exceeded:
            raise
    if guard.exceeded:
        reason = f"tas {guard.last['tas']:.0%}, conteneur {guard.last['conteneur']:.0%}"
        print(f"renouvellement du processus : {reason}", flush=True)
        insert("monitoring.job_runs", ["job", "started_at", "finished_at", "status", "rows_processed", "message"],
               [("stream_renouvellement", started, datetime.now(timezone.utc), "success", None, reason)])
        spark.stop()
        raise SystemExit(RENEW)


if __name__ == "__main__":
    main()
