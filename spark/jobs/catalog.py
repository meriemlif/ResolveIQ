"""Génère le catalogue (CATALOGUE.md + catalog.json) à partir des tables Delta réelles."""
import json
from pathlib import Path

import yaml
from delta.tables import DeltaTable

from spark.common import LAKE, REPORTS, job_run, session
from spark.gold import publish, save


def main() -> None:
    documented = yaml.safe_load(Path("/app/governance/catalog.yml").read_text(encoding="utf-8"))
    with job_run("catalog") as report:
        spark, entries = session("catalog"), []
        for log in sorted(Path(LAKE).glob("*/*/_delta_log")):
            path, name = log.parent, f"{log.parent.parent.name}.{log.parent.name}"
            df = spark.read.format("delta").load(str(path))
            history = DeltaTable.forPath(spark, str(path)).history(1).first()
            meta = documented["tables"].get(name)
            entries.append({
                "table": name, "documentee": meta is not None, **(meta or {}),
                "lignes": df.count(), "version_delta": history.version,
                "modifiee_le": history.timestamp.isoformat(),
                "colonnes": [{"nom": f.name, "type": f.dataType.simpleString(),
                              "description": documented["columns"].get(f.name, "")}
                             for f in df.schema.fields]})
        out = Path(REPORTS) / "catalog"
        out.mkdir(parents=True, exist_ok=True)
        (out / "catalog.json").write_text(json.dumps(entries, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
        lines = ["# Catalogue de données SupportAI Analytics", "",
                 "Généré par `python -m spark.jobs.catalog` depuis les tables Delta.", "",
                 "| Table | Grain | Source | Classification | Rétention | Lignes |",
                 "|---|---|---|---|---|---|"]
        lines += [f"| {e['table']} | {e.get('grain', '?')} | {e.get('source', '?')} | "
                  f"{e.get('classification', '?')} | {e.get('retention_days', '?')} j | {e['lignes']} |"
                  for e in entries]
        for e in entries:
            lines += ["", f"## {e['table']}", "", e.get("description", "**Non documentée**"), "",
                      "| Colonne | Type | Description |", "|---|---|---|"]
            lines += [f"| {c['nom']} | {c['type']} | {c['description']} |" for c in e["colonnes"]]
        (out / "CATALOGUE.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        save(spark.createDataFrame(
            [(e["table"], json.dumps(e, ensure_ascii=False)) for e in entries], "nom string, fiche string"),
            "catalogue")
        publish(spark, ["catalogue"])
        report["rows"] = len(entries)
        missing = [e["table"] for e in entries if not e["documentee"]]
        print(f"{len(entries)} tables cataloguées ; non documentées : {missing or 'aucune'}")


if __name__ == "__main__":
    main()
