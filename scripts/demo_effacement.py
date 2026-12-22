"""Démonstration du droit à l'effacement, de la source aux tables servies, dans un environnement jetable.

    python scripts/demo_effacement.py        (environ 10 minutes)

Deux conteneurs sont créés avec leur propre stockage, leurs propres mots de passe et 1 000 tickets fictifs,
puis supprimés. Aucune donnée de la plateforme n'est lue ni modifiée.
"""
import secrets
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PG, APP, NET = "supportai-effacement-pg", "supportai-effacement-app", "supportai-effacement"
NAMES = ["POSTGRES", "SOURCE", "CDC", "ANALYTICS", "GRAFANA_DB", "AIRFLOW_DB", "MLFLOW_DB", "RESOLVEIQ_DB", "RESOLVEIQ_APP"]
SECRETS = {f"{n}_PASSWORD": secrets.token_hex(12) for n in NAMES}

CHOOSE = """
import pandas as pd
t = pd.read_parquet('/tmp/demo/landing/tickets.parquet').dropna(subset=['id'])
e = pd.read_parquet('/tmp/demo/landing/feedbacks.parquet')
n = t[t.owner_id.isin(e.client_id)].groupby('owner_id').size()
print(n.sort_values().index[-1])
"""
PUBLISH = """
import sys
from spark.common import connect, session, table
s = session('demo')
rows = [(r[0],) for r in s.read.format('delta').load(table('gold', 'fact_tickets')).select('ticket_id').collect()]
with connect() as c, c.cursor() as cur:
    cur.execute('CREATE TABLE serving.tickets_ouverts (ticket_id bigint)')
    cur.executemany('INSERT INTO serving.tickets_ouverts VALUES (%s)', rows)
"""
DELETE = """
import sys
from spark.common import connect
with connect('support_ops', 'source_app') as c, c.cursor() as cur:
    for t, w in (('feedbacks', 'client_id = %s'), ('ticket_events', 'ticket_id IN (SELECT id FROM support.tickets WHERE owner_id = %s)'),
                 ('tickets', 'owner_id = %s'), ('users', 'id = %s')):
        cur.execute(f'DELETE FROM support.{t} WHERE {w}', (int(sys.argv[1]),))
        print(f'  source support.{t} : {cur.rowcount} ligne(s) supprimée(s)')
"""
SEARCH = """
import sys
from pathlib import Path
import pyarrow as pa, pyarrow.compute as pc, pyarrow.parquet as pq
from pyspark.sql import functions as F
from spark.common import session
from spark.erasure import pseudonym
client = sys.argv[1]
key = session('demo').range(1).select(pseudonym(F.lit(client))).first()[0]
clear, pseudo, seen = {}, {}, 0
for path in sorted(Path('/tmp/demo/lakehouse').glob('**/*.parquet')):
    if '_delta_log' in path.parts:
        continue
    seen += 1
    layer = '/'.join(path.relative_to('/tmp/demo/lakehouse').parts[:2])
    for row in pq.read_table(path).to_pylist():
        if client in (row.get('owner_id'), row.get('client_id')) or f'"owner_id":"{client}"' in str(row.get('_raw')):
            clear[layer] = clear.get(layer, 0) + 1
        if key in map(str, row.values()) or key in str(row.get('_raw')):
            pseudo[layer] = pseudo.get(layer, 0) + 1
print(f'  {seen} fichiers Parquet lus, anciennes versions comprises')
print(f'  lignes portant son identifiant  : {clear or "aucune"}')
print(f'  lignes portant son pseudonyme   : {pseudo or "aucune"}')
if sys.argv[2] == 'absent' and (clear or set(pseudo) - {'silver/effacements'}):
    raise SystemExit('ECHEC : la personne est encore présente')
"""


def docker(*args, check=True) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8")
    if check and done.returncode:
        raise SystemExit(f"Échec : {args[-3:]}\n{done.stdout[-1500:]}\n{done.stderr[-2500:]}")
    return done.stdout


def step(title: str, *command, show=lambda line: line.startswith("  ")) -> str:
    print(f"\n== {title}", flush=True)
    out = docker("exec", "-w", "/app", APP, "python", *command)
    print("\n".join(line for line in out.splitlines() if show(line)), flush=True)
    return out


def chain() -> None:
    for module in ("bronze_batch", "silver_batch", "gold"):
        step(module, "-m", f"spark.jobs.{module}", show=lambda line: line.startswith(f"[{module}]"))


def main() -> None:
    docker("network", "create", NET)
    try:
        env = [x for k, v in SECRETS.items() for x in ("-e", f"{k}={v}")]
        docker("run", "-d", "--name", PG, "--network", NET, "--network-alias", "postgres", "--memory", "512m", *env,
               "-e", "POSTGRES_USER=bigdata_admin", "-e", "POSTGRES_DB=support_ops",
               "-v", f"{(ROOT / 'ingestion/postgres').as_posix()}:/docker-entrypoint-initdb.d:ro", "postgres:17",
               "-c", "wal_level=logical")
        docker("run", "-d", "--name", APP, "--network", NET, "--memory", "3g", *env, "-e", "PGHOST=postgres",
               "-e", "PSEUDONYM_KEY=cle-de-demonstration", "-e", "DATA_DIR=/tmp/demo", "-e", "SPARK_DRIVER_MEMORY=1500m",
               "-v", f"{ROOT.as_posix()}:/app:ro", "supportai-bigdata/platform:local", "sleep", "infinity")
        for _ in range(120):     # l'initialisation redémarre PostgreSQL : on attend la dernière base créée
            if "resolveiq" in docker("exec", PG, "psql", "-h", "127.0.0.1", "-U", "bigdata_admin", "-d", "support_ops",
                                     "-Atc", "SELECT datname FROM pg_database", check=False):
                break
            time.sleep(1)
        step("1 000 tickets fictifs", "-m", "data_generator.generate_history", "--tickets", "1000", "--out", "/tmp/demo/landing",
             show=lambda line: "tickets" in line)
        step("source PostgreSQL", "-m", "data_generator.seed_source", "--tickets", "1000", show=bool)
        chain()
        step("copie servie", "-c", PUBLISH)
        client = step("client choisi : celui qui a le plus de tickets", "-c", CHOOSE, show=bool).strip().splitlines()[-1]
        step("AVANT", "-c", SEARCH, client, "present")
        step("à blanc : rien n'est modifié", "-m", "spark.jobs.erase", "--client", client,
             show=lambda line: line.startswith(("  ", "ATTENTION")))
        step("suppression dans l'application source", "-c", DELETE, client)
        step("effacement", "-m", "spark.jobs.erase", "--client", client, "--apply",
             show=lambda line: line.startswith(("  ", "ATTENTION", "[")))
        step("APRÈS", "-c", SEARCH, client, "absent")
        print("\n== rejeu complet du même export, qui contient toujours cette personne")
        chain()
        step("APRÈS LE REJEU", "-c", SEARCH, client, "absent")
    finally:
        docker("rm", "-f", "-v", PG, APP, check=False)
        docker("network", "rm", NET, check=False)


if __name__ == "__main__":
    main()
