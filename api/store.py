"""Accès en lecture seule aux tables publiées par Spark (schémas serving et monitoring)."""
import os
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import psycopg2
import yaml
from psycopg2.extras import RealDictCursor
from psycopg2.pool import PoolError, ThreadedConnectionPool


class Unavailable(Exception):
    """Base injoignable ou table pas encore publiée : l'API répond 503, jamais de valeur inventée."""


@lru_cache
def conf() -> dict:
    path = os.environ.get("PLATFORM_CONFIG", "/app/config/platform.yml")
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


_pool: ThreadedConnectionPool | None = None
_lock = threading.Lock()


@contextmanager
def _connection():
    global _pool
    try:
        with _lock:
            if _pool is None:
                _pool = ThreadedConnectionPool(
                    1, 16, host=os.environ.get("PGHOST", "postgres"),
                    port=os.environ.get("PGPORT", "5432"), dbname="analytics", user="resolveiq_ro",
                    password=os.environ["RESOLVEIQ_DB_PASSWORD"], connect_timeout=3)
        cnx = _pool.getconn()
    except (psycopg2.OperationalError, PoolError) as error:
        raise Unavailable("La base analytique ne répond pas.") from error
    broken = False
    try:
        cnx.autocommit = True
        yield cnx
    except (psycopg2.OperationalError, psycopg2.InterfaceError) as error:
        broken = True
        raise Unavailable("La base analytique ne répond pas.") from error
    except psycopg2.errors.UndefinedTable as error:
        raise Unavailable("Les données ne sont pas encore publiées par la chaîne Spark.") from error
    finally:
        _pool.putconn(cnx, close=broken)


def aware(value):
    """Spark publie ses horodatages en UTC, dans des colonnes sans fuseau : on le rétablit ici."""
    return (value.replace(tzinfo=timezone.utc)
            if isinstance(value, datetime) and value.tzinfo is None else value)


def rows(sql: str, params: dict | None = None) -> list[dict]:
    # Une connexion restée dans le pool peut avoir été coupée par un redémarrage de PostgreSQL.
    for attempt in (1, 2):
        try:
            with _connection() as cnx, cnx.cursor(cursor_factory=RealDictCursor) as cur:
                cur.execute(sql, params or {})
                return [{k: aware(v) for k, v in r.items()} for r in cur.fetchall()]
        except Unavailable:
            if attempt == 2:
                raise
    return []


def one(sql: str, params: dict | None = None) -> dict:
    found = rows(sql, params)
    return found[0] if found else {}


_cache: dict = {}


def cached(key, seconds: float, load):
    """Cache court en mémoire : plusieurs onglets ouverts ne multiplient pas les requêtes."""
    now = time.monotonic()
    hit = _cache.get(key)
    if hit and now - hit[0] < seconds:
        return hit[1]
    value = load()
    if len(_cache) > 500:
        _cache.clear()
    _cache[key] = (now, value)
    return value
