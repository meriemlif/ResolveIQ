"""Comptes locaux, sessions et permissions. Base « resolveiq » séparée des données d'analyse.

- mots de passe : scrypt avec sel aléatoire ; jamais journalisés ni renvoyés ;
- session : jeton aléatoire dans un cookie HttpOnly, SameSite=Strict ; seule son empreinte est stockée ;
- essais limités par compte et par adresse ; chaque connexion est consignée ;
- permissions vérifiées ici, côté serveur : l'interface ne fait que masquer ce qui serait refusé.
"""
import hashlib
import hmac
import logging
import os
import secrets
import threading
from contextlib import contextmanager
from typing import Annotated

import psycopg2
from fastapi import Cookie, Depends, HTTPException, Request
from psycopg2.extras import RealDictCursor
from psycopg2.pool import PoolError, ThreadedConnectionPool

from api.store import Unavailable

log = logging.getLogger("resolveiq.auth")
COOKIE, HOURS = "resolveiq_session", 8
MAX_FAILURES, MAX_PER_ADDRESS, WINDOW = 5, 30, "15 minutes"
LOG_KEPT = "180 days"     # durée de conservation du journal des connexions

# Moindre privilège : les mesures individuelles des conseillers sont réservées au responsable, et
# l'administrateur technique gère la plateforme sans accéder aux analyses du personnel.
ROLES = {
    "responsable": ("Responsable du support", {
        "pilotage", "analyse", "decision", "equipes", "satisfaction", "modeles", "qualite"}),
    "analyste": ("Data Analyst", {
        "pilotage", "analyse", "decision", "satisfaction", "modeles", "qualite", "supervision"}),
    "admin": ("Administrateur technique", {"pilotage", "modeles", "qualite", "supervision", "comptes"}),
}
DEMO = {"responsable": "RESOLVEIQ_RESPONSABLE_PASSWORD", "analyste": "RESOLVEIQ_ANALYSTE_PASSWORD",
        "admin": "RESOLVEIQ_ADMIN_PASSWORD"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS comptes (
    id SERIAL PRIMARY KEY, identifiant TEXT UNIQUE NOT NULL, mot_de_passe TEXT NOT NULL,
    role TEXT NOT NULL, actif BOOLEAN NOT NULL DEFAULT true, cree_le TIMESTAMPTZ NOT NULL DEFAULT now());
CREATE TABLE IF NOT EXISTS sessions (
    empreinte TEXT PRIMARY KEY, compte_id INTEGER NOT NULL REFERENCES comptes ON DELETE CASCADE,
    expire_le TIMESTAMPTZ NOT NULL);
CREATE TABLE IF NOT EXISTS connexions (
    id BIGSERIAL PRIMARY KEY, le TIMESTAMPTZ NOT NULL DEFAULT now(), identifiant TEXT NOT NULL,
    adresse TEXT, reussie BOOLEAN NOT NULL);
CREATE INDEX IF NOT EXISTS connexions_le ON connexions (le);
"""
_pool: ThreadedConnectionPool | None = None
_lock = threading.Lock()


@contextmanager
def cursor():
    global _pool
    try:
        with _lock:
            if _pool is None:
                pool = ThreadedConnectionPool(
                    1, 8, host=os.environ.get("PGHOST", "postgres"), port=os.environ.get("PGPORT", "5432"),
                    dbname="resolveiq", user="resolveiq_app", password=os.environ["RESOLVEIQ_APP_PASSWORD"],
                    connect_timeout=3)
                setup(pool)
                _pool = pool
        cnx = _pool.getconn()
        if cnx.closed or not alive(cnx):     # connexion coupée par un redémarrage de PostgreSQL
            _pool.putconn(cnx, close=True)
            cnx = _pool.getconn()
            if not alive(cnx):
                _pool.putconn(cnx, close=True)
                raise PoolError("connexions perdues")
    except (psycopg2.OperationalError, PoolError) as error:
        raise Unavailable("La base des comptes ne répond pas.") from error
    try:
        with cnx, cnx.cursor(cursor_factory=RealDictCursor) as cur:
            yield cur
    finally:
        _pool.putconn(cnx, close=bool(cnx.closed))


def alive(cnx) -> bool:
    try:
        with cnx, cnx.cursor() as cur:
            cur.execute("SELECT 1")
        return True
    except (psycopg2.OperationalError, psycopg2.InterfaceError):
        return False


def setup(pool) -> None:
    """Crée les tables, puis un compte par rôle s'il n'existe pas encore."""
    cnx = pool.getconn()
    try:
        with cnx, cnx.cursor() as cur:
            cur.execute("SELECT pg_advisory_xact_lock(7741)")
            cur.execute(SCHEMA)
            for role, variable in DEMO.items():
                if os.environ.get(variable):
                    cur.execute("SELECT 1 FROM comptes WHERE identifiant = %s", (role,))
                    if cur.fetchone() is None:
                        cur.execute("INSERT INTO comptes (identifiant, mot_de_passe, role) VALUES (%s, %s, %s)",
                                    (role, hashed(os.environ[variable]), role))
    finally:
        pool.putconn(cnx)


def hashed(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    return f"{salt.hex()}${hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()}"


def matches(password: str, stored: str) -> bool:
    return hmac.compare_digest(hashed(password, bytes.fromhex(stored.split('$')[0])), stored)


NOBODY = hashed(secrets.token_hex(16))     # même durée de calcul pour un compte inexistant


def fingerprint(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def public(account: dict) -> dict:
    label, permissions = ROLES[account["role"]]
    return {"identifiant": account["identifiant"], "role": account["role"], "role_libelle": label,
            "permissions": sorted(permissions)}


def login(name: str, password: str, address: str) -> tuple[str, dict]:
    name = name.strip().lower()
    with cursor() as cur:
        cur.execute(f"""SELECT count(*) FILTER (WHERE identifiant = %(nom)s AND le > coalesce(
                            (SELECT max(le) FROM connexions WHERE reussie AND identifiant = %(nom)s),
                            '-infinity')) AS compte, count(*) FILTER (WHERE adresse = %(adresse)s) AS adresse
                        FROM connexions WHERE NOT reussie AND le > now() - interval '{WINDOW}'""",
                    {"nom": name, "adresse": address})
        failures = cur.fetchone()
        if failures["compte"] >= MAX_FAILURES or failures["adresse"] >= MAX_PER_ADDRESS:
            raise HTTPException(429, "Trop d’essais. Réessayez dans 15 minutes.")
        cur.execute("SELECT * FROM comptes WHERE identifiant = %s AND actif", (name,))
        account = cur.fetchone()
        valid = matches(password, account["mot_de_passe"] if account else NOBODY) and account is not None
        cur.execute("INSERT INTO connexions (identifiant, adresse, reussie) VALUES (%s, %s, %s)",
                    (name[:60], address, valid))
        token = secrets.token_urlsafe(32)
        if valid:
            cur.execute("DELETE FROM sessions WHERE expire_le < now()")
            cur.execute(f"DELETE FROM connexions WHERE le < now() - interval '{LOG_KEPT}'")
            cur.execute(f"INSERT INTO sessions VALUES (%s, %s, now() + interval '{HOURS} hours')",
                        (fingerprint(token), account["id"]))
    if not valid:     # après la transaction, pour que l'échec reste consigné
        raise HTTPException(401, "Identifiant ou mot de passe incorrect.")
    return token, public(account)


def session(token: str | None) -> dict | None:
    if not token:
        return None
    with cursor() as cur:
        cur.execute("""SELECT c.* FROM sessions s JOIN comptes c ON c.id = s.compte_id
                       WHERE s.empreinte = %s AND s.expire_le > now() AND c.actif""", (fingerprint(token),))
        return cur.fetchone()


def logout(token: str | None) -> None:
    if token:
        with cursor() as cur:
            cur.execute("DELETE FROM sessions WHERE empreinte = %s", (fingerprint(token),))


def same_origin(request: Request) -> None:
    """Refuse une écriture demandée depuis un autre site, en plus du cookie SameSite."""
    origin = request.headers.get("origin")
    if origin and origin.split("://")[-1] != request.headers.get("host"):
        raise HTTPException(403, "Origine refusée.")


def current(resolveiq_session: Annotated[str | None, Cookie()] = None) -> dict:
    account = session(resolveiq_session)
    if account is None:
        raise HTTPException(401, "Connectez-vous pour continuer.")
    return account


def need(permission: str):
    def check(account: Annotated[dict, Depends(current)]) -> dict:
        if permission not in ROLES[account["role"]][1]:
            log.warning("acces refuse : role=%s permission=%s", account["role"], permission)
            raise HTTPException(403, "Votre rôle ne donne pas accès à cette page.")
        return account
    return Depends(check)


def accounts() -> dict:
    with cursor() as cur:
        cur.execute("""SELECT c.identifiant, c.role, c.actif, c.cree_le,
                              (SELECT max(le) FROM connexions x WHERE x.identifiant = c.identifiant AND x.reussie)
                                  AS derniere_connexion,
                              (SELECT count(*) FROM sessions s WHERE s.compte_id = c.id AND s.expire_le > now())
                                  AS sessions
                       FROM comptes c ORDER BY c.identifiant""")
        found = [dict(r) for r in cur.fetchall()]
        cur.execute("SELECT le, identifiant, reussie FROM connexions ORDER BY le DESC LIMIT 20")
        return {"comptes": found, "connexions": [dict(r) for r in cur.fetchall()],
                "roles": [{"role": r, "libelle": label, "permissions": sorted(p)} for r, (label, p) in ROLES.items()]}


def create(name: str, password: str, role: str) -> None:
    with cursor() as cur:
        cur.execute("""INSERT INTO comptes (identifiant, mot_de_passe, role) VALUES (%s, %s, %s)
                       ON CONFLICT (identifiant) DO NOTHING RETURNING id""", (name, hashed(password), role))
        if cur.fetchone() is None:
            raise HTTPException(409, "Cet identifiant existe déjà.")


def change(name: str, author: dict, role: str | None, active: bool | None) -> None:
    if name == author["identifiant"]:
        raise HTTPException(409, "Vous ne pouvez pas modifier votre propre accès.")
    with cursor() as cur:
        cur.execute("""UPDATE comptes SET role = coalesce(%s, role), actif = coalesce(%s, actif)
                       WHERE identifiant = %s RETURNING id""", (role, active, name))
        found = cur.fetchone()
        if found is None:
            raise HTTPException(404, "Compte inconnu.")
        cur.execute("DELETE FROM sessions WHERE compte_id = %s", (found["id"],))   # droits appliqués aussitôt


def new_password(account: dict, old: str, new: str) -> None:
    if not matches(old, account["mot_de_passe"]):
        raise HTTPException(403, "Le mot de passe actuel est incorrect.")
    with cursor() as cur:
        cur.execute("UPDATE comptes SET mot_de_passe = %s WHERE id = %s", (hashed(new), account["id"]))
        cur.execute("DELETE FROM sessions WHERE compte_id = %s", (account["id"],))
