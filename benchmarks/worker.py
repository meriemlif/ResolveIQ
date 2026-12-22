"""Mesures PostgreSQL et Spark sur les mêmes données et les mêmes requêtes. Appelé par benchmarks/run.py.

Les tables sont celles du projet (tickets, événements, évaluations), générées avec la graine fixe, sans
anomalie. Chaque moteur renvoie ses lignes au client ; la durée comprend donc l'exécution complète.
"""
import argparse
import io
import json
import os
import time
from pathlib import Path

ROOT = Path("/tmp/bench")
AS_OF, SEED, DAYS = 1_766_188_800, 42, 365        # 20 décembre 2025 : fixe, donc données identiques à chaque essai

SQL = {
    "comptage": ("ticket_events", """
        SELECT action, count(*) AS n, count(detail) AS details, min(id) AS premier, max(id) AS dernier
        FROM ticket_events GROUP BY action"""),
    "agregat": ("tickets", """
        SELECT category, priority, count(*) AS n, count(resolved_at) AS resolus, avg({h}) AS moyenne,
               percentile_cont(0.9) WITHIN GROUP (ORDER BY {h}) AS p90
        FROM tickets GROUP BY category, priority"""),
    "jointure_sla": ("tickets+ticket_events", """
        WITH ev AS (SELECT ticket_id, min(created_at) FILTER (WHERE action = 'réponse envoyée (résolu)') AS fin,
                           count(*) FILTER (WHERE action = 'rouvert par le client') AS retours
                    FROM ticket_events GROUP BY ticket_id)
        SELECT {mois} AS mois, t.category, count(*) AS n, sum(ev.retours) AS retours,
               sum(CASE WHEN {fin} > CASE t.priority WHEN 'Élevée' THEN 8 WHEN 'Normale' THEN 24 ELSE 48 END
                        THEN 1 ELSE 0 END) AS hors_delai
        FROM tickets t JOIN ev ON ev.ticket_id = t.id GROUP BY {mois}, t.category"""),
    "cube": ("tickets", """
        SELECT coalesce(mois, 'Tous') AS mois, coalesce(category, 'Tous') AS c, coalesce(priority, 'Tous') AS p,
               coalesce(channel, 'Tous') AS k, count(*) AS n, avg(duree) AS duree
        FROM (SELECT {mois} AS mois, category, priority, channel, {h} AS duree FROM tickets t) x
        GROUP BY CUBE (mois, category, priority, channel)"""),
    "fenetre": ("ticket_events", """
        SELECT action, count(*) AS n, avg({ecart}) AS attente FROM (
            SELECT action, created_at,
                   lag(created_at) OVER (PARTITION BY ticket_id ORDER BY created_at, id) AS avant
            FROM ticket_events) e
        GROUP BY action"""),
    "recherche": ("1 ticket", """
        SELECT t.id, t.status, e.id AS evenement, e.action FROM tickets t
        JOIN ticket_events e ON e.ticket_id = t.id WHERE t.id = {id}"""),
}
SPARK = {"h": "(unix_micros(resolved_at) - unix_micros(created_at)) / 3.6e9D", "mois": "date_format(t.created_at, 'yyyy-MM')",
         "fin": "(unix_micros(ev.fin) - unix_micros(t.created_at)) / 3.6e9D",
         "ecart": "(unix_micros(created_at) - unix_micros(avant)) / 3.6e9D"}
PG = {"h": "extract(epoch FROM resolved_at - created_at)::float8 / 3600", "mois": "to_char(t.created_at, 'YYYY-MM')",
      "fin": "extract(epoch FROM ev.fin - t.created_at)::float8 / 3600",
      "ecart": "extract(epoch FROM created_at - avant)::float8 / 3600"}
DDL = {"tickets": "id bigint, title text, description text, status text, category text, priority text, channel text, "
                  "owner_id bigint, assigned_to_id bigint, resolved_by_id bigint, created_at timestamptz, "
                  "resolved_at timestamptz, closed_at timestamptz, updated_at timestamptz",
       "ticket_events": "id bigint, ticket_id bigint, actor_id bigint, action text, detail text, created_at timestamptz",
       "feedbacks": "id bigint, ticket_id bigint, client_id bigint, agent_id bigint, rating bigint, created_at timestamptz"}


def emit(**values) -> None:
    print("MESURE " + json.dumps(values, ensure_ascii=False), flush=True)


def size(path: Path) -> int:
    return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())


def pg(n: int):
    import psycopg2
    cnx = psycopg2.connect(host="supportai-bench-pg", dbname="bench", user="bench", password=os.environ["BENCH_PW"])
    cnx.autocommit = True
    cur = cnx.cursor()
    cur.execute(f"CREATE SCHEMA IF NOT EXISTS t{n}")
    cur.execute(f"SET search_path = t{n}; SET timezone = 'UTC'")
    return cur


def spark_session(app="bench"):
    from spark.common import session
    return session(app)


def generate(n: int) -> None:
    import pandas as pd
    from data_generator.generate_history import build

    out = ROOT / str(n) / "parquet"
    out.mkdir(parents=True, exist_ok=True)
    started = time.time()
    tables, rows = build(n, SEED, AS_OF, DAYS), {}
    for name in DDL:
        frame = tables[name]
        for column in [c for c in frame if c.endswith("_at")]:
            frame[column] = pd.to_datetime(frame[column], utc=True, format="ISO8601").astype("datetime64[us, UTC]")
        frame.to_parquet(out / f"{name}.parquet", index=False, row_group_size=100_000)
        rows[name] = len(frame)
    emit(etape="generation", moteur="-", debut=started, fin=time.time(), lignes=rows, octets=size(out))


def load_pg(n: int) -> None:
    import pyarrow.csv as pc
    import pyarrow.parquet as pq

    cur, total = pg(n), 0.0
    first = time.time()
    for name, ddl in DDL.items():
        cur.execute(f"DROP TABLE IF EXISTS {name}")
        cur.execute(f"CREATE TABLE {name} ({ddl})")
        for batch in pq.ParquetFile(ROOT / str(n) / "parquet" / f"{name}.parquet").iter_batches(100_000):
            buffer = io.BytesIO()
            pc.write_csv(batch, buffer, pc.WriteOptions(include_header=False))
            buffer.seek(0)
            started = time.monotonic()             # la conversion en CSV n'est pas comptée
            cur.copy_expert(f"COPY {name} FROM STDIN WITH CSV", buffer)
            total += time.monotonic() - started
    started = time.monotonic()
    cur.execute("ALTER TABLE tickets ADD PRIMARY KEY (id)")
    cur.execute("CREATE INDEX ON ticket_events (ticket_id)")
    cur.execute("VACUUM ANALYZE")
    index = time.monotonic() - started
    cur.execute(f"SELECT sum(pg_table_size(c.oid)), sum(pg_indexes_size(c.oid)) FROM pg_class c "
                f"JOIN pg_namespace s ON s.oid = c.relnamespace WHERE s.nspname = 't{n}' AND relkind = 'r'")
    data, indexes = map(int, cur.fetchone())
    emit(etape="chargement", moteur="PostgreSQL", debut=first, fin=time.time(), secondes=total + index,
         octets=data + indexes, octets_index=indexes)


def load_spark(n: int) -> None:
    spark = spark_session()
    started = time.time()
    for name in DDL:
        spark.read.parquet(str(ROOT / str(n) / "parquet" / f"{name}.parquet")).write.format("delta").mode(
            "overwrite").save(str(ROOT / str(n) / "delta" / name))
    emit(etape="chargement", moteur="Spark", debut=started, fin=time.time(), secondes=time.time() - started,
         octets=size(ROOT / str(n) / "delta"))


def workers(plan: dict) -> int:
    return max([plan.get("Workers Launched", 0)] + [workers(p) for p in plan.get("Plans", [])])


def run(engine: str, n: int, cores: int, state: str, only: str | None) -> None:
    """state=froid : première exécution d'un moteur juste démarré ; chaud : 1 essai écarté puis 3 mesurés."""
    started = time.time()
    if engine == "pg":
        cur = pg(n)
        cur.execute(f"SET max_parallel_workers_per_gather = {cores - 1}")

        def execute(sql):
            cur.execute(sql)
            return cur.fetchall()
    else:
        spark = spark_session()
        for name in DDL:
            spark.read.format("delta").load(str(ROOT / str(n) / "delta" / name)).createOrReplaceTempView(name)
        execute = lambda sql: [tuple(r) for r in spark.sql(sql).collect()]
    ready = time.time() - started
    for name, (reads, text) in SQL.items():
        if only and name != only:
            continue
        sql = text.format(id=n // 2, **(PG if engine == "pg" else SPARK))
        if state == "chaud":
            execute(sql)
        times, first = [], time.time()
        for _ in range(1 if state == "froid" else 3):
            begin = time.monotonic()
            rows = execute(sql)
            times.append(time.monotonic() - begin)
        last, extra = time.time(), {}
        if engine == "pg" and state == "chaud":
            cur.execute("EXPLAIN (ANALYZE, FORMAT JSON) " + sql)
            extra["processus"] = 1 + workers(cur.fetchone()[0][0]["Plan"])
        rows = sorted([[float(v) if isinstance(v, float) else int(v) if hasattr(v, "is_integer") or isinstance(v, int)
                        or type(v).__name__ == "Decimal" else v for v in r] for r in rows], key=str)
        out = ROOT / "resultats"
        out.mkdir(exist_ok=True)
        (out / f"{engine}_{n}_{name}_{cores}_{state}.json").write_text(json.dumps(rows, ensure_ascii=False))
        emit(etape="requete", moteur="PostgreSQL" if engine == "pg" else "Spark", tickets=n, requete=name, lit=reads,
             coeurs=cores, etat=state, durees=times, demarrage=ready, resultat=len(rows), debut=first, fin=last, **extra)


def same(a, b) -> bool:
    if isinstance(a, float) or isinstance(b, float):
        return a is not None and b is not None and abs(a - b) <= 1e-9 * max(1, abs(a), abs(b))
    return a == b


def compare() -> None:
    """Toutes les exécutions d'une requête doivent donner le même résultat, quel que soit le moteur."""
    groups = {}
    for path in sorted((ROOT / "resultats").glob("*.json")):
        engine, n, rest = path.stem.split("_", 2)
        name = rest.rsplit("_", 2)[0]
        groups.setdefault((int(n), name), []).append(sorted(json.loads(path.read_text()), key=lambda r: str(
            [v for v in r if not isinstance(v, float)])))
    for (n, name), found in sorted(groups.items()):
        ok = all(len(f) == len(found[0]) and all(same(x, y) for r, s in zip(f, found[0]) for x, y in zip(r, s))
                 for f in found)
        emit(etape="equivalence", tickets=n, requete=name, executions=len(found), lignes=len(found[0]), identiques=ok)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["generate", "load_pg", "load_spark", "pg", "spark", "compare"])
    parser.add_argument("--tickets", type=int, default=0)
    parser.add_argument("--cores", type=int, default=4)
    parser.add_argument("--state", default="chaud")
    parser.add_argument("--query")
    a = parser.parse_args()
    if a.step == "compare":
        compare()
    elif a.step in ("pg", "spark"):
        run(a.step, a.tickets, a.cores, a.state, a.query)
    else:
        {"generate": generate, "load_pg": load_pg, "load_spark": load_spark}[a.step](a.tickets)
