"""Applique la rétention du catalogue : purge Bronze et quarantaine au-delà de leur durée.

Sans --apply, affiche seulement ce qui serait supprimé.
"""
import argparse
from pathlib import Path

import yaml
from delta.tables import DeltaTable

from spark.common import exists, job_run, lake_lock, session, table


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    tables = yaml.safe_load(Path("/app/governance/catalog.yml").read_text(encoding="utf-8"))["tables"]
    with lake_lock(), job_run("retention") as report:
        spark, total = session("retention"), 0
        for name, meta in tables.items():
            layer, short = name.split(".")
            path = table(layer, short)
            if not (layer == "bronze" or short == "quarantine") or not exists(spark, path):
                continue
            condition = f"_ingested_at < current_timestamp() - INTERVAL {int(meta['retention_days'])} DAYS"
            count = spark.read.format("delta").load(path).filter(condition).count()
            print(f"{name} : {count} lignes au-delà de {meta['retention_days']} jours")
            if args.apply and count:
                DeltaTable.forPath(spark, path).delete(condition)
                total += count
        report["rows"] = total


if __name__ == "__main__":
    main()
