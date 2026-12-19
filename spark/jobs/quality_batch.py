"""Contrôles Great Expectations du lot historique, à l'entrée de Silver.

Échoue (et bloque Silver dans Airflow) si le schéma change ou si une règle bloquante
dépasse MAX_REJECT % de lignes fautives ; sous ce seuil, les lignes iront en quarantaine.
"""
import os

from quality.rules import rules
from quality.validate import run_suite
from spark.common import job_run, session, table
from spark.jobs.bronze_batch import load_id
from spark.silver import META, SCHEMAS, typed

MAX_REJECT = float(os.environ.get("MAX_REJECT_PERCENT", "5"))


def main() -> None:
    with job_run("quality_batch") as report:
        spark, problems, total = session("quality-batch"), [], 0
        for name in SCHEMAS:
            raw = (spark.read.format("delta").load(table("bronze", f"{name}_batch"))
                   .filter(f"_load_id = '{load_id()}'"))
            df = typed(raw, name).drop("_raw", *META).persist()
            total += df.count()
            blocking = {r.name for r in rules(name) if r.blocking} | {"schema_respecte"}
            for r in run_suite(df, name, "batch"):
                mark = "OK " if r["success"] else "KO "
                print(f"  {mark}{name}.{r['expectation']} : {r['unexpected'] or 0} / {r['evaluated']}")
                failed_schema = r["expectation"] == "schema_respecte" and not r["success"]
                if r["expectation"] in blocking and (failed_schema or (r["percent"] or 0) > MAX_REJECT):
                    problems.append(f"{name}.{r['expectation']}")
            df.unpersist()
        report["rows"] = total
        if problems:
            raise ValueError(f"Qualité insuffisante (> {MAX_REJECT} %) : {problems}")


if __name__ == "__main__":
    main()
