"""Silver → Gold : étoile et variables ML (tables), puis cube et KPI (cube)."""
import argparse

from spark.common import job_run, lake_lock, session
from spark.gold import build, build_cube, build_tables


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=["all", "tables", "cube"], default="all")
    stage = parser.parse_args().stage
    with lake_lock(), job_run("gold" if stage == "all" else f"gold_{stage}") as report:
        spark = session("gold")
        report["rows"] = {"all": build, "tables": build_tables, "cube": build_cube}[stage](spark)
        if stage != "tables":
            spark.sql("SELECT * FROM kpi_global").show(truncate=False, vertical=True)
            spark.sql("SELECT * FROM reconciliation").show(truncate=False)


if __name__ == "__main__":
    main()
