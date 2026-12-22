"""Briques partagées : session Spark, chemins du lakehouse, référentiel métier, PostgreSQL."""
import os
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import psycopg2
import yaml

DATA = os.environ.get("DATA_DIR", "/data")
LANDING = f"{DATA}/landing"
LAKE = f"{DATA}/lakehouse"
CHECKPOINTS = f"{DATA}/checkpoints"
REPORTS = f"{DATA}/reports"


@lru_cache
def conf() -> dict:
    path = os.environ.get("PLATFORM_CONFIG", "/app/config/platform.yml")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def table(layer: str, name: str) -> str:
    return f"{LAKE}/{layer}/{name}"


def session(app: str):
    from pyspark.sql import SparkSession

    spark = (
        SparkSession.builder.appName(f"supportai-{app}")
        .master(f"local[{os.environ.get('SPARK_CORES', '4')}]")
        .config("spark.driver.memory", os.environ.get("SPARK_DRIVER_MEMORY", "2500m"))
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog",
                "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.shuffle.partitions", "8")
        .config("spark.sql.session.timeZone", "UTC")
        .config("spark.sql.warehouse.dir", f"{DATA}/warehouse")
        .config("spark.local.dir", f"{DATA}/tmp")
        .config("spark.ui.enabled", "false")
        .config("spark.ui.showConsoleProgress", "false")
        # L'historique des requêtes reste en mémoire même sans interface : on le borne.
        .config("spark.sql.ui.retainedExecutions", "5")
        .config("spark.ui.retainedJobs", "20")
        .config("spark.ui.retainedStages", "20")
        .config("spark.ui.retainedTasks", "200")
        # Journal Delta lu en 4 partitions au lieu de 50 : adapté à une seule machine.
        .config("spark.databricks.delta.snapshotPartitions", "4")
        # Même raison pour l'inventaire des fichiers par VACUUM (10 000 tâches par défaut).
        .config("spark.sql.sources.parallelPartitionDiscovery.parallelism", "8")
        .getOrCreate()
    )
    spark.sparkContext.setLogLevel("ERROR")
    return spark


def exists(spark, path: str) -> bool:
    from delta.tables import DeltaTable

    return DeltaTable.isDeltaTable(spark, path)


def connect(database: str = "analytics", user: str = "analytics"):
    password = os.environ["SOURCE_PASSWORD" if user == "source_app" else "ANALYTICS_PASSWORD"]
    return psycopg2.connect(host=os.environ.get("PGHOST", "postgres"), dbname=database,
                            user=user, password=password)


def insert(table_name: str, columns: list[str], rows: list[tuple]) -> None:
    from psycopg2.extras import execute_values

    if not rows:
        return
    with connect() as cnx, cnx.cursor() as cur:
        execute_values(cur, f"INSERT INTO {table_name} ({', '.join(columns)}) VALUES %s", rows)


@contextmanager
def lake_lock():
    """Un seul traitement écrit dans Silver/Gold à la fois (batch, flux ou prédiction)."""
    cnx = connect()
    try:
        with cnx.cursor() as cur:
            cur.execute("SELECT pg_advisory_lock(20261219)")
        yield
    finally:
        cnx.close()  # la fermeture de la session libère le verrou


@contextmanager
def job_run(name: str):
    """Journalise chaque traitement (durée, volume, erreur) dans monitoring.job_runs."""
    started, report = datetime.now(timezone.utc), {"rows": None, "message": None}
    status = "success"
    try:
        yield report
    except Exception as error:
        status, report["message"] = "failed", f"{type(error).__name__}: {error}"[:500]
        raise
    finally:
        finished = datetime.now(timezone.utc)
        insert("monitoring.job_runs",
               ["job", "started_at", "finished_at", "status", "rows_processed", "message"],
               [(name, started, finished, status, report["rows"], report["message"])])
        print(f"[{name}] {status} en {(finished - started).total_seconds():.1f} s "
              f"— lignes : {report['rows']} {report['message'] or ''}", flush=True)
