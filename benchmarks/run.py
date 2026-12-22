"""Banc d'essai reproductible PostgreSQL / Spark, dans deux conteneurs jetables.

    python benchmarks/run.py                 10 000, 100 000 et 1 000 000 tickets (environ 15 minutes)
    python benchmarks/run.py 10000           un seul volume, pour vérifier le banc
    python benchmarks/run.py --requete comptage    une seule requête ; ses mesures complètent les fichiers existants

Rien n'est lu ni écrit dans les données du projet : les deux conteneurs ont leur propre stockage, supprimé
avec eux. Mêmes limites pour les deux moteurs : 4 processeurs, 4 Go. Résultats dans docs/audit/.
"""
import argparse
import csv
import json
import secrets
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PG, SPARK, NET = "supportai-bench-pg", "supportai-bench-spark", "supportai-bench"
LIMITS = ["--cpus", "4", "--memory", "4g", "--memory-swap", "4g"]
SAMPLER = ("while :; do echo $(date +%s.%N) $(grep -E '^(anon|shmem) ' /sys/fs/cgroup/memory.stat | cut -d' ' -f2); "
           "sleep 0.1; done > /tmp/memoire.txt")
QUERIES = ("comptage", "agregat", "jointure_sla", "cube", "fenetre", "recherche")
PASSWORD = secrets.token_hex(12)


def docker(*args, check=True, **kwargs) -> str:
    done = subprocess.run(["docker", *args], capture_output=True, text=True, encoding="utf-8", **kwargs)
    if check and done.returncode:
        raise SystemExit(f"docker {' '.join(args[:4])}\n{done.stdout[-2000:]}\n{done.stderr[-3000:]}")
    return done.stdout


def ready() -> None:
    for _ in range(120):
        if subprocess.run(["docker", "exec", PG, "pg_isready", "-h", "127.0.0.1", "-U", "bench"], capture_output=True).returncode == 0:
            return
        time.sleep(0.5)
    raise SystemExit("PostgreSQL ne répond pas")


def sampler(name: str) -> None:
    docker("exec", "-d", name, "sh", "-c", SAMPLER)


def peak(name: str, begin: float, end: float) -> float | None:
    values = []
    for line in docker("exec", name, "cat", "/tmp/memoire.txt").splitlines():
        parts = line.split()
        if len(parts) == 3 and begin - .2 <= float(parts[0]) <= end + .2:
            values.append(int(parts[1]) + int(parts[2]))
    return round(max(values) / 2**20) if values else None


def forget_files(name: str, folder: str) -> None:
    """Vide le cache disque de Linux pour ces fichiers seulement."""
    docker("exec", "-u", "root", name, "sh", "-c",
           f"sync; find {folder} -type f -exec dd if={{}} iflag=nocache count=0 status=none \\;")


def worker(*args, cores=4) -> list[dict]:
    out = docker("exec", "-e", f"SPARK_CORES={cores}", "-e", "SPARK_DRIVER_MEMORY=2500m", "-e", "DATA_DIR=/tmp/bench/spark",
                 "-w", "/app", SPARK, "python", "-m", "benchmarks.worker", *map(str, args))
    found = [json.loads(line[7:]) for line in out.splitlines() if line.startswith("MESURE ")]
    for m in found:
        if m["etape"] in ("requete", "chargement"):
            m["memoire_mo"] = peak(PG if m["moteur"] == "PostgreSQL" else SPARK, m["debut"], m["fin"])
        print({k: v for k, v in m.items() if k not in ("debut", "fin")}, flush=True)
    return found


def cold(volumes, queries) -> list[dict]:
    """Moteur redémarré et fichiers absents du cache avant CHAQUE requête."""
    found = []
    for n in volumes:
        for query in queries:
            docker("stop", PG)
            docker("start", PG)
            ready()
            forget_files(PG, "/var/lib/postgresql/data/base")
            sampler(PG)
            found += worker("pg", "--tickets", n, "--state", "froid", "--query", query)
            forget_files(SPARK, f"/tmp/bench/{n}/delta")
            found += worker("spark", "--tickets", n, "--state", "froid", "--query", query)
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tickets", type=int, nargs="*", default=[10_000, 100_000, 1_000_000])
    parser.add_argument("--requete", choices=QUERIES)
    args = parser.parse_args()
    volumes, only = args.tickets, ["--query", args.requete] if args.requete else []
    docker("network", "create", NET)
    try:
        docker("run", "-d", "--name", PG, "--network", NET, *LIMITS, "--shm-size", "1g",
               "-e", "POSTGRES_USER=bench", "-e", "POSTGRES_DB=bench", "-e", f"POSTGRES_PASSWORD={PASSWORD}", "postgres:17",
               "-c", "shared_buffers=1GB", "-c", "work_mem=64MB", "-c", "maintenance_work_mem=256MB",
               "-c", "effective_cache_size=3GB", "-c", "max_wal_size=4GB", "-c", "max_parallel_workers=4",
               "-c", "random_page_cost=1.1")
        docker("run", "-d", "--name", SPARK, "--network", NET, *LIMITS, "-e", f"BENCH_PW={PASSWORD}", "-e", "PSEUDONYM_KEY=banc",
               "-v", f"{ROOT.as_posix()}:/app:ro", "supportai-bigdata/platform:local", "sleep", "infinity")
        ready()
        sampler(PG)
        sampler(SPARK)
        measures, sizes = [], []
        for n in volumes:
            for step in ("generate", "load_pg", "load_spark"):
                sizes += [{**m, "tickets": n} for m in worker(step, "--tickets", n)]
        for n in volumes:
            for cores in ((1, 2, 4) if n == max(volumes) else (4,)):
                measures += worker("pg", "--tickets", n, "--cores", cores, *only)
                measures += worker("spark", "--tickets", n, "--cores", cores, *only, cores=cores)
        measures += cold(volumes, [args.requete] if args.requete else QUERIES)
        checks = worker("compare")
    finally:
        docker("rm", "-f", "-v", PG, SPARK, check=False)       # créés par ce script, volume anonyme compris
        docker("network", "rm", NET, check=False)
    save(volumes, sizes, measures, checks, bool(only))
    if not all(c["identiques"] for c in checks):
        raise SystemExit("Les deux moteurs ne donnent pas les mêmes résultats.")


def save(volumes, sizes, measures, checks, append) -> None:
    folder = ROOT / "docs/audit"
    suffix = "" if volumes == [10_000, 100_000, 1_000_000] else "_essai"
    rows = {m["tickets"]: m["lignes"] for m in sizes if m["etape"] == "generation"}
    read = lambda n, what: 1 if what == "1 ticket" else sum(rows[n][t] for t in what.split("+"))
    equal = {(c["tickets"], c["requete"]): c["identiques"] for c in checks}
    if not append:
        save_volumes(folder / f"benchmark_volumes{suffix}.csv", rows, sizes)
    with open(folder / f"benchmark_requetes{suffix}.csv", "a" if append else "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        if not append:
            out.writerow(["tickets", "requete", "moteur", "etat", "coeurs_autorises", "processus_pg", "mediane_s", "min_s", "max_s",
                          "lignes_lues", "lignes_par_s", "memoire_max_mo", "demarrage_moteur_s", "resultats_identiques"])
        for m in measures:
            median, lines = statistics.median(m["durees"]), read(m["tickets"], m["lit"])
            out.writerow([m["tickets"], m["requete"], m["moteur"], m["etat"], m["coeurs"], m.get("processus", ""),
                          round(median, 4), round(min(m["durees"]), 4), round(max(m["durees"]), 4), lines, round(lines / median),
                          m["memoire_mo"], round(m["demarrage"], 2) if m["moteur"] == "Spark" else "", equal[m["tickets"], m["requete"]]])
    print("écrit dans docs/audit/")


def save_volumes(path, rows, sizes) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        out = csv.writer(f)
        out.writerow(["tickets", "lignes_total", "moteur", "chargement_s", "taille_mo", "dont_index_mo", "parquet_source_mo", "memoire_max_mo"])
        source = {m["tickets"]: m["octets"] for m in sizes if m["etape"] == "generation"}
        for m in sizes:
            if m["etape"] == "chargement":
                out.writerow([m["tickets"], sum(rows[m["tickets"]].values()), m["moteur"], round(m["secondes"], 2),
                              round(m["octets"] / 2**20, 1), round(m.get("octets_index", 0) / 2**20, 1),
                              round(source[m["tickets"]] / 2**20, 1), m["memoire_mo"]])


if __name__ == "__main__":
    main()
