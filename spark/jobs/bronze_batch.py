"""Chemin batch, étape 1 : fichiers historiques → Delta Bronze, sans filtre ni correction.

Rejouable : recharger le même export remplace sa propre partition au lieu de l'empiler.
"""
import hashlib
from pathlib import Path

from pyspark.sql import functions as F

from spark.common import LANDING, job_run, session, table
from spark.silver import SCHEMAS


def load_id() -> str:
    """Empreinte de l'export : identifie un chargement de façon stable."""
    return hashlib.sha256(Path(LANDING, "manifest.json").read_bytes()).hexdigest()[:12]


def main() -> None:
    load = load_id()
    with job_run("bronze_batch") as report:
        spark, total = session("bronze-batch"), 0
        for name, schema in SCHEMAS.items():
            df = (spark.read.parquet(f"{LANDING}/{name}.parquet")
                  .select(*[F.col(c).cast("string") for c in schema])
                  .withColumn("_source", F.lit("batch"))
                  .withColumn("_file", F.input_file_name())
                  .withColumn("_load_id", F.lit(load))
                  .withColumn("_ingested_at", F.current_timestamp()))
            path = table("bronze", f"{name}_batch")
            (df.write.format("delta").mode("overwrite").partitionBy("_load_id")
             .option("replaceWhere", f"_load_id = '{load}'").save(path))
            count = spark.read.format("delta").load(path).filter(
                F.col("_load_id") == load).count()
            print(f"  bronze/{name}_batch : {count} lignes (chargement {load})")
            total += count
        report["rows"] = total


if __name__ == "__main__":
    main()
