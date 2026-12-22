"""Modèles, qualité des données et supervision : uniquement des états et des mesures enregistrés."""
import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

from api import queue
from api.store import Unavailable, cached, one, rows

REGISTRY = "supportai-risque-sla"
link = os.environ.get
MLFLOW, CONNECT = link("MLFLOW_URL", "http://mlflow:5000"), link("CONNECT_URL", "http://connect:8083")
AIRFLOW, GRAFANA = link("AIRFLOW_URL", "http://airflow:8080"), link("GRAFANA_URL", "http://grafana:3000")


def fetch(url: str):
    with urllib.request.urlopen(url, timeout=2.5) as response:
        return json.load(response)


def run_link(run_id: str) -> str | None:
    """Adresse de l'exécution dans MLflow, ou None si MLflow ne la connaît pas."""
    def load():
        try:
            info = fetch(f"{MLFLOW}/api/2.0/mlflow/runs/get?run_id={run_id}")["run"]["info"]
            return f"{link('LIEN_MLFLOW', '')}/#/experiments/{info['experiment_id']}/runs/{run_id}"
        except (OSError, KeyError, ValueError):
            return None
    return cached(("mlflow", run_id), 60, load)


def models(jeu: str | None) -> dict:
    p = queue.model()
    evaluation = cached("ml_evaluation", 60, lambda: rows("SELECT * FROM serving.ml_evaluation ORDER BY pr_auc DESC"))
    # Les mesures réservées ne valent que pour la version évaluée.
    sets = [s for s in ("validation", "test", "réserve")
            if any(e["jeu"] == s and e["retenu"] and e["version"] == p["version"] for e in evaluation)]
    if not sets:
        raise Unavailable("Aucune évaluation n'est publiée pour la version en service.")
    jeu = jeu if jeu in sets else sets[-1]

    def load(name: str) -> list[dict]:       # noms internes fixes
        return cached((name, jeu), 60, lambda: rows(f"SELECT * FROM serving.{name} WHERE jeu = %(j)s", {"j": jeu}))

    curves: dict[str, list] = {}
    for r in sorted(load("ml_courbes"), key=lambda r: r["seuil"]):
        curves.setdefault(r["modele"], []).append({k: r[k] for k in ("seuil", "vp", "fp", "fn", "vn")})
    try:
        candidate = cached("ml_candidat", 30, lambda: rows("SELECT * FROM serving.ml_candidat ORDER BY role DESC"))
    except Unavailable:
        candidate = []
    return {
        "actif": {k: p.get(k) for k in ("name", "version", "threshold", "strategy", "trained_at", "train_from",
                                        "test_from", "test_to", "folds", "sizes")},
        "lien_mlflow": run_link(p["run_id"]), "jeux": sets, "jeu": jeu,
        "evaluation": evaluation, "courbes": curves, "calibration": load("ml_calibration"),
        "segments": [s for s in load("ml_segments") if s["modele"] == p["name"]],
        "importance": cached("ml_importance", 60, lambda: rows(
            "SELECT variable, poids FROM serving.ml_importance ORDER BY abs(poids) DESC LIMIT 14")),
        "candidat": candidate}


def quality() -> dict:
    def load():
        latest = rows("""SELECT DISTINCT ON (table_name, expectation, column_name) *
                         FROM monitoring.quality_results WHERE source = 'batch'
                         ORDER BY table_name, expectation, column_name, run_at DESC""")
        return {
            "bilan": one("SELECT * FROM serving.data_quality"),
            "motifs": rows("SELECT * FROM serving.quarantine_reasons ORDER BY lignes DESC"),
            "chemins": rows("SELECT * FROM serving.reconciliation ORDER BY tickets DESC"),
            "controles": [{"table": r["table_name"], "regle": r["expectation"], "colonne": r["column_name"],
                           "reussi": r["success"], "evaluees": r["evaluated"], "ecarts": r["unexpected"],
                           "le": r["run_at"]} for r in latest],
            "historique": rows("""SELECT date_trunc('hour', run_at) AS heure, source, count(*) AS controles,
                                         count(*) FILTER (WHERE success) AS reussis,
                                         coalesce(sum(unexpected), 0)::int AS ecarts
                                  FROM monitoring.quality_results GROUP BY 1, 2 ORDER BY 1 DESC LIMIT 60""")[::-1],
            "flux": one("""SELECT coalesce(sum(events), 0)::int AS evenements, coalesce(sum(rejected), 0)::int AS rejets,
                                  coalesce(sum(duplicates), 0)::int AS doublons, count(*) AS lots
                           FROM monitoring.stream_batches WHERE finished_at > now() - interval '24 hours'""")}
    try:
        catalog = cached("catalogue", 60, lambda: [json.loads(r["fiche"]) for r in rows(
            "SELECT fiche FROM serving.catalogue ORDER BY nom")])
    except Unavailable:
        catalog = []
    return {**cached("qualite", 15, load), "catalogue": catalog}


def probe(name: str, role: str, url: str | None, check) -> dict:
    """Un composant est « actif » si une opération réelle a réussi, pas si son port est ouvert."""
    started = time.monotonic()
    try:
        state, proof = check()
    except Unavailable as error:
        state, proof = "arrete", str(error)
    except OSError:
        state, proof = "arrete", "Ne répond pas."
    except (KeyError, ValueError, TypeError):
        state, proof = "degrade", "Réponse inattendue."
    return {"nom": name, "role": role, "etat": state, "preuve": proof, "lien": url,
            "duree_ms": round((time.monotonic() - started) * 1000)}


def beat() -> tuple[dict, bool]:
    b = one("SELECT beat_at, detail, now() AS n FROM monitoring.heartbeats WHERE component = 'streaming'") or {}
    return b.get("detail") or {}, bool(b) and b["n"] - b["beat_at"] < timedelta(seconds=120)


def postgres():
    n = one("SELECT count(*) AS n FROM pg_tables WHERE schemaname = 'serving'")["n"]
    return "actif", f"Requête exécutée, {n} tables publiées."


def kafka():
    detail, alive = beat()
    k = detail.get("kafka")
    if not alive or not k:
        return "inconnu", "Mesuré par Spark : le flux est arrêté ou vient de démarrer."
    if k.get("dernier") is None or k["dernier"] < k["position"]:
        return "inconnu", "Dernier offset Kafka indisponible. Retard non mesurable sur ce lot."
    behind = k["dernier"] - k["position"]
    return ("actif" if behind < 5000 else "degrade"), (
        f"Somme des offsets sur {k['sujets']} sujets au dernier relevé : {k['position']}, écart de {behind}.")


def debezium():
    s = fetch(f"{CONNECT}/connectors/supportai-postgres/status")
    states = [s["connector"]["state"], *[t["state"] for t in s["tasks"]]]
    ok = len(states) > 1 and set(states) == {"RUNNING"}
    return ("actif" if ok else "degrade"), (
        f"Connecteur {states[0]}, {len(states) - 1} tâche(s) : {', '.join(states[1:]) or 'aucune'}.")


def spark():
    detail, alive = beat()
    if not alive:
        return "arrete", "Aucun signe de vie depuis plus de 2 minutes."
    memory = detail.get("memoire")
    return "actif", "Flux en cours" + (f", mémoire du conteneur à {100 * memory['conteneur']:.0f} %." if memory else ".")


def airflow():
    h = fetch(f"{AIRFLOW}/health")
    ok = h["scheduler"]["status"] == h["metadatabase"]["status"] == "healthy"
    last = one("SELECT finished_at FROM monitoring.job_runs WHERE job = 'dag_complet' ORDER BY finished_at DESC LIMIT 1")
    return ("actif" if ok else "degrade"), ("Planificateur et base : " + ("sains." if ok else "en défaut.") + (
        "" if last else " Aucune exécution complète enregistrée."))


def mlflow():
    v = fetch(f"{MLFLOW}/api/2.0/mlflow/registered-models/alias?name={REGISTRY}&alias=champion")["model_version"]
    same = str(v["version"]) == str(queue.model()["version"])
    return ("actif" if same else "degrade"), f"Registre lu : version {v['version']} en service" + (
        "." if same else ", différente de la version appliquée.")


def grafana():
    ok = fetch(f"{GRAFANA}/api/health")["database"] == "ok"
    return ("actif" if ok else "degrade"), "Base interne valide." if ok else "Base interne en défaut."


def components() -> list[dict]:
    checks = [("PostgreSQL", "Source et tables publiées", None, postgres),
              ("Debezium", "Capture des changements", None, debezium),
              ("Kafka", "Transport des événements", None, kafka),
              ("Spark", "Traitement du flux", None, spark),
              ("Airflow", "Orchestration du batch", link("LIEN_AIRFLOW"), airflow),
              ("MLflow", "Suivi et registre des modèles", link("LIEN_MLFLOW"), mlflow),
              ("Grafana", "Supervision technique", link("LIEN_GRAFANA"), grafana)]
    with ThreadPoolExecutor(len(checks)) as pool:
        return list(pool.map(lambda c: probe(*c), checks))


def supervision() -> dict:
    def load():
        return {
            "mesure_le": datetime.now(timezone.utc), "composants": components(),
            "traitements": rows("""SELECT DISTINCT ON (job) job, started_at AS debut, finished_at AS fin, status AS etat,
                                          rows_processed AS lignes FROM monitoring.job_runs
                                   ORDER BY job, finished_at DESC"""),
            "erreurs": rows("""SELECT job, finished_at AS le, left(split_part(message, E'\\n', 1), 220) AS message
                               FROM monitoring.job_runs WHERE status = 'failed'
                               ORDER BY finished_at DESC LIMIT 8"""),
            "jour": one("""SELECT count(*) FILTER (WHERE status = 'failed') AS erreurs, count(*) AS traitements,
                                  count(*) FILTER (WHERE job = 'stream_renouvellement') AS renouvellements
                           FROM monitoring.job_runs WHERE finished_at > now() - interval '24 hours'"""),
            "evenements": one("""SELECT coalesce(sum(events), 0)::int AS recus,
                                        coalesce(sum(rejected), 0)::int AS rejetes,
                                        percentile_cont(0.5) WITHIN GROUP (ORDER BY lag_seconds) AS retard_median,
                                        percentile_cont(0.95) WITHIN GROUP (ORDER BY lag_seconds) AS retard_p95
                                 FROM monitoring.stream_batches WHERE finished_at > now() - interval '24 hours'"""),
            "lots": rows("""SELECT batch_id AS lot, finished_at AS le, events AS evenements,
                                   duration_ms::int AS duree_ms, lag_seconds AS retard_s
                            FROM monitoring.stream_batches ORDER BY finished_at DESC LIMIT 80""")[::-1]}
    return {**cached("supervision", 10, load),
            "liens": {n: link(f"LIEN_{n.upper()}") for n in ("mlflow", "airflow", "grafana", "streamlit")}}
