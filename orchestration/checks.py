"""Contrôles courts et bornés appelés par le DAG Airflow. Un échec fait échouer la tâche."""
import json
import os
import sys
import urllib.error
from datetime import datetime, timezone
from pathlib import Path

from spark.common import LANDING, connect, insert


def query(sql: str, database: str = "analytics", user: str = "analytics"):
    with connect(database, user) as cnx, cnx.cursor() as cur:
        cur.execute(sql)
        return cur.fetchall()


def sources() -> None:
    import pyarrow.parquet as pq

    manifest = json.loads(Path(LANDING, "manifest.json").read_text(encoding="utf-8"))
    for name, expected in manifest["rows"].items():
        found = pq.ParquetFile(f"{LANDING}/{name}.parquet").metadata.num_rows
        assert found == expected, f"{name} : {found} lignes au lieu de {expected}"
        print(f"fichier {name} : {found} lignes")
    count = query("SELECT count(*) FROM support.tickets", "support_ops", "source_app")[0][0]
    print(f"source PostgreSQL joignable : {count} tickets")


def streaming() -> None:
    """Connecteur en échec = tâche en échec. Profil « stream » éteint = avertissement."""
    from ingestion.register_connector import healthy, status

    try:
        state = status()
    except urllib.error.HTTPError as error:
        raise SystemExit(f"Kafka Connect répond mais le connecteur est absent : {error}")
    except OSError as error:
        print(f"AVERTISSEMENT : chemin temps réel arrêté ({error}). Le batch continue seul.")
        return
    if not healthy(state):
        raise SystemExit(f"Connecteur Debezium en erreur : {json.dumps(state)[:600]}")
    last = query("SELECT max(finished_at), extract(epoch FROM now() - max(finished_at)) "
                 "FROM monitoring.stream_batches")[0]
    print(f"Debezium RUNNING ; dernier micro-lot traité : {last[0]} (il y a {last[1]} s)")


def evaluation() -> None:
    rows = query("SELECT modele, retenu, pr_auc, roc_auc, f1 FROM serving.ml_metrics")
    for row in rows:
        print(row)
    chosen = next(r for r in rows if r[1])
    reference = max(r[2] for r in rows if r[0].startswith("Référence"))
    assert chosen[2] > reference, (f"{chosen[0]} (PR-AUC {chosen[2]:.4f}) ne bat pas la "
                                   f"référence ({reference:.4f})")
    print(f"{chosen[0]} bat la meilleure référence : {chosen[2]:.4f} > {reference:.4f}")
    for row in query("SELECT role, version, pr_auc, brier, avis FROM serving.ml_candidat ORDER BY role DESC"):
        print("comparaison :", row)
    print("Aucune mise en service automatique : python -m ml.promote reste une décision humaine.")


def mlflow() -> None:
    import mlflow as ml

    ml.set_tracking_uri(os.environ["MLFLOW_TRACKING_URI"])
    version = ml.MlflowClient().get_model_version_by_alias("supportai-risque-sla", "champion")
    run = ml.get_run(version.run_id)
    assert run.data.metrics, "aucune métrique enregistrée"
    print(f"MLflow : version {version.version}, exécution {version.run_id}, "
          f"{len(run.data.metrics)} métriques, {len(run.data.params)} paramètres")


def dashboard() -> None:
    for name in ("kpi_global", "kpi_daily", "cube_tickets", "ml_metrics", "tickets_a_risque"):
        count = query(f"SELECT count(*) FROM serving.{name}")[0][0]
        print(f"serving.{name} : {count} lignes")
        assert count or name == "tickets_a_risque", f"serving.{name} est vide"
    print("KPI calculés le", query("SELECT calcule_le FROM serving.kpi_global")[0][0])
    run = os.environ.get("AIRFLOW_CTX_DAG_RUN_ID")
    if run:     # dernière tâche du DAG : toutes les précédentes ont réussi
        now = datetime.now(timezone.utc)
        insert("monitoring.job_runs", ["job", "started_at", "finished_at", "status", "rows_processed", "message"],
               [("dag_complet", now, now, "success", None, run)])


if __name__ == "__main__":
    {"sources": sources, "streaming": streaming, "evaluation": evaluation, "mlflow": mlflow,
     "dashboard": dashboard}[sys.argv[1]]()
