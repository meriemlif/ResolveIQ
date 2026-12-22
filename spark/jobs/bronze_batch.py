"""Chemin batch, étape 1 : fichiers historiques → Delta Bronze, sans filtre ni correction.

Toutes les colonnes du fichier sont conservées, même inconnues de Silver. Elles sont écrites en texte,
pour qu'une valeur illisible n'arrête rien ; le type d'origine est gardé dans _source_schema, ce qui
permet de reconstruire exactement le fichier (contrôlé par scripts/check_integrity.py). Seule exception :
les personnes effacées à leur demande (spark/erasure.py).

Rejouable : recharger le même export remplace sa propre partition au lieu de l'empiler.
"""
import hashlib
import json
from pathlib import Path

from pyspark.sql import DataFrame
from pyspark.sql import functions as F
from pyspark.sql.types import ArrayType, BinaryType, MapType, StructType

from spark.common import LANDING, job_run, session, table
from spark.erasure import without_erased
from spark.silver import SCHEMAS


def load_id() -> str:
    """Empreinte de l'export : identifie un chargement de façon stable."""
    return hashlib.sha256(Path(LANDING, "manifest.json").read_bytes()).hexdigest()[:12]


def as_received(df: DataFrame, name: str) -> DataFrame:
    """Chaque colonne en texte réversible, avec le schéma d'origine."""
    missing = [c for c in SCHEMAS[name] if c not in df.columns]
    if missing:
        raise ValueError(f"{name} : colonnes attendues absentes de l'export : {missing}")
    extra = [c for c in df.columns if c not in SCHEMAS[name]]
    if extra:
        print(f"  {name} : colonnes inconnues de Silver, conservées dans Bronze : {extra}")

    def text(field):
        if isinstance(field.dataType, (ArrayType, MapType, StructType)):
            return F.to_json(F.col(f"`{field.name}`")).alias(field.name)
        if isinstance(field.dataType, BinaryType):
            return F.base64(F.col(f"`{field.name}`")).alias(field.name)
        return F.col(f"`{field.name}`").cast("string").alias(field.name)

    return (df.select(*[text(f) for f in df.schema.fields], F.input_file_name().alias("_file"))
            .withColumn("_source_schema", F.lit(df.schema.json())))


def restored(bronze: DataFrame) -> DataFrame:
    """Opération inverse : le fichier d'origine, avec ses types, à partir d'un seul chargement Bronze."""
    schema = StructType.fromJson(json.loads(bronze.select("_source_schema").first()[0]))

    def value(field):
        column = F.col(f"`{field.name}`")
        if isinstance(field.dataType, (ArrayType, MapType, StructType)):
            return F.from_json(column, field.dataType).alias(field.name)
        if isinstance(field.dataType, BinaryType):
            return F.unbase64(column).alias(field.name)
        return column.cast(field.dataType).alias(field.name)

    return bronze.select(*[value(f) for f in schema.fields])


def main() -> None:
    load = load_id()
    with job_run("bronze_batch") as report:
        spark, total = session("bronze-batch"), 0
        for name in SCHEMAS:
            df = (without_erased(as_received(spark.read.parquet(f"{LANDING}/{name}.parquet"), name), name)
                  .withColumn("_source", F.lit("batch"))
                  .withColumn("_load_id", F.lit(load))
                  .withColumn("_ingested_at", F.current_timestamp()))
            path = table("bronze", f"{name}_batch")
            (df.write.format("delta").mode("overwrite").partitionBy("_load_id")
             .option("replaceWhere", f"_load_id = '{load}'").option("mergeSchema", "true").save(path))
            count = spark.read.format("delta").load(path).filter(
                F.col("_load_id") == load).count()
            print(f"  bronze/{name}_batch : {count} lignes (chargement {load})")
            total += count
        report["rows"] = total


if __name__ == "__main__":
    main()
