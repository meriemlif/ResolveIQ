"""Chemin batch, étape 2 : Bronze → contrôles Great Expectations → Silver."""
import argparse

from spark.common import job_run, lake_lock, session, table
from spark.jobs.bronze_batch import load_id
from spark.silver import SCHEMAS, mask_quarantine, to_silver


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--already-checked", action="store_true",
                        help="contrôles déjà exécutés par spark.jobs.quality_batch")
    args = parser.parse_args()
    with lake_lock(), job_run("silver_batch") as report:
        spark, total = session("silver-batch"), 0
        for name in SCHEMAS:
            raw = (spark.read.format("delta").load(table("bronze", f"{name}_batch"))
                   .filter(f"_load_id = '{load_id()}'"))
            result = to_silver(raw, name, "batch", already_checked=args.already_checked)
            print(f"  silver/{name} : {result}")
            total += result["received"]
        mask_quarantine(spark)
        report["rows"] = total


if __name__ == "__main__":
    main()
