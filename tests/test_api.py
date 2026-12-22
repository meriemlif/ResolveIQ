"""Intégration : l'API interrogée contre la base publiée, en lecture seule.

À lancer par scripts/test.ps1, plateforme démarrée. Les totaux sont
recalculés ici par d'autres requêtes que celles de l'API.
"""
import http.cookiejar
import json
import os
import secrets
import urllib.error
import urllib.parse
import urllib.request

import pytest

if not os.environ.get("RESOLVEIQ_DB_PASSWORD"):
    pytest.skip("base ResolveIQ non configurée", allow_module_level=True)

import psycopg2  # noqa: E402

from api.store import rows  # noqa: E402

BASE = os.environ.get("RESOLVEIQ_URL", "http://127.0.0.1:8000")


ROLES = ("responsable", "analyste", "admin")


class Client:
    """Un navigateur : il garde son cookie de session."""

    def __init__(self, name=None, password=None):
        self.opener = urllib.request.build_opener(
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
        if name:
            assert self.send("POST", "/session", identifiant=name, mot_de_passe=password) == 200

    def get(self, path, **params):
        url = f"{BASE}/api{path}?{urllib.parse.urlencode(params, doseq=True)}"
        with self.opener.open(url, timeout=30) as response:
            return json.load(response)

    def status(self, path, **params):
        try:
            self.get(path, **params)
            return 200
        except urllib.error.HTTPError as error:
            return error.code

    def send(self, method, path, origin=None, **body):
        headers = {"Content-Type": "application/json", **({"Origin": origin} if origin else {})}
        request = urllib.request.Request(f"{BASE}/api{path}", json.dumps(body).encode(), headers, method=method)
        try:
            with self.opener.open(request, timeout=30) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code


_clients = {}


def as_role(role):
    if role not in _clients:
        _clients[role] = Client(role, os.environ[f"RESOLVEIQ_{role.upper()}_PASSWORD"])
    return _clients[role]


def get(path, **params):
    return as_role("responsable").get(path, **params)


def status(path, **params):
    return as_role("responsable").status(path, **params)


def test_open_tickets_match_the_published_table():
    page = get("/tickets", size=100)
    total = rows("SELECT count(*) AS n FROM serving.tickets_ouverts")[0]["n"]
    assert page["total"] == total == sum(page["niveaux"].values())


def test_pagination_covers_every_ticket_once():
    first = get("/tickets", size=100, sort="creation")
    seen = [t["id"] for p in range(1, first["total"] // 100 + 2)
            for t in get("/tickets", size=100, sort="creation", page=p)["tickets"]]
    assert len(seen) == len(set(seen)) == first["total"]


def test_filters_match_sql():
    for category, priority in (("Retour", "Normale"), ("Paiement", "Élevée")):
        expected = rows("SELECT count(*) AS n FROM serving.tickets_ouverts WHERE category = %(c)s "
                        "AND initial_priority = %(p)s", {"c": category, "p": priority})[0]["n"]
        found = get("/tickets", category=category, priority=priority, size=100)
        assert found["total"] == expected
        assert {(t["categorie"], t["priorite"]) for t in found["tickets"]} <= {(category, priority)}


@pytest.mark.parametrize("days", [7, 30, 90])
def test_overview_totals_match_gold(days):
    data = get("/overview", days=days)
    start, end = data["periode"]["debut"], data["periode"]["fin"]
    row = rows("SELECT sum(crees) AS c, sum(resolus) AS r, sum(echeances) AS e, sum(depassements) AS d "
               "FROM serving.kpi_flux_jour WHERE date BETWEEN %(a)s AND %(b)s", {"a": start, "b": end})[0]
    assert (data["flux"]["crees"], data["flux"]["resolus"]) == (row["c"], row["r"])
    assert (data["sla"]["echeances"], data["sla"]["depassements"]) == (row["e"], row["d"])
    for group in (data["series"], data["categories"]):
        assert sum(g["echeances"] for g in group) == row["e"]
        assert sum(g["depassements"] for g in group) == row["d"]
    assert len(data["series"]) == days


def test_overview_filters_add_up():
    whole = get("/overview", days=30)
    parts = [get("/overview", days=30, priority=p) for p in ("Basse", "Normale", "Élevée")]
    assert sum(p["flux"]["crees"] for p in parts) == whole["flux"]["crees"]
    assert sum(p["file"]["ouverts"] for p in parts) == whole["file"]["ouverts"]


def test_daily_flow_agrees_with_the_cube():
    """Même fait, deux agrégats Gold : la somme des créations vaut le total général du cube."""
    flow = rows("SELECT sum(crees) AS n, max(calcule_le) AS t FROM serving.kpi_flux_jour")[0]
    kpi = rows("SELECT tickets AS n FROM serving.kpi_global")[0]
    assert flow["n"] == kpi["n"]


def test_invalid_input_is_refused():
    assert status("/overview", days=12) == 422
    assert status("/tickets", category="Inconnue") == 422
    assert status("/tickets", q="1 OR 1=1") == 422
    assert status("/tickets", sort="id; DROP TABLE x") == 422
    assert status("/tickets", size=5000) == 422
    assert status("/nimporte") == 404


def test_the_database_role_cannot_write():
    cnx = psycopg2.connect(host=os.environ.get("PGHOST", "postgres"), dbname="analytics",
                           user="resolveiq_ro", password=os.environ["RESOLVEIQ_DB_PASSWORD"])
    with cnx.cursor() as cur:
        cur.execute("SET default_transaction_read_only = off")   # même en levant la protection de session
        cnx.commit()
        with pytest.raises(psycopg2.errors.InsufficientPrivilege):
            cur.execute("DELETE FROM serving.kpi_global")
    cnx.close()


def test_ticket_sheet_explains_the_published_score():
    import math
    sample = get("/tickets", sort="risque_initial", desc="true", size=20)["tickets"]
    explained = 0
    for t in sample:
        sheet = get(f"/tickets/{t['id']}")
        assert sheet["ticket"]["id"] == t["id"]
        published = rows("SELECT action FROM serving.evenements_ouverts WHERE ticket_id = %(i)s", {"i": t["id"]})
        assert len(sheet["evenements"]) == len(published)
        e = sheet["explication"]
        if e:
            margin = e["log_odds_moyen"] + sum(f["log_odds"] for f in e["facteurs"])
            assert 1 / (1 + math.exp(-margin)) == pytest.approx(t["risque_initial"], abs=1e-9)
            explained += 1
    assert explained >= len(sample) * .9
    assert status("/tickets/1") == 404
    assert status("/tickets/abc") == 422


def test_simulator_matches_published_matrices_and_changes_nothing():
    before = get("/meta")["regles"]
    s = get("/simulateur", jeu="test", seuil=0.3, capacite=10, cout_fn=5, cout_fp=2)
    row = rows("""SELECT c.* FROM serving.ml_courbes c JOIN serving.ml_evaluation e
                  ON e.modele = c.modele AND e.jeu = c.jeu
                  WHERE e.retenu AND c.jeu = 'test' AND c.seuil = 0.3""")[0]
    found = s["historique"]["simule"]
    assert [found[k] for k in ("vp", "fp", "fn", "vn")] == [row[k] for k in ("vp", "fp", "fn", "vn")]
    assert found["cout"] == 5 * row["fn"] + 2 * row["fp"]
    assert s["projection"]["simule"]["signales"] >= s["projection"]["actuel"]["signales"]
    scenarios = {p["scenario"]: p for p in s["historique"]["scenarios"]}
    assert set(scenarios) == {"rappel", "precision", "f1", "cout", "capacite", "cout_capacite"}
    assert len(s["historique"]["scenarios"]) == 6
    validation = get("/simulateur", capacite=10, cout_fn=5, cout_fp=2)["historique"]
    assert validation["jeu"] == "validation"
    feasible = [p for p in validation["courbe"] if p["signales_par_jour"] <= 10]
    best = min(feasible, key=lambda p: (p["cout"], p["fn"], p["fp"], p["seuil"]))
    assert scenarios["cout_capacite"]["seuil"] == best["seuil"]
    assert get("/meta")["regles"] == before
    assert status("/simulateur", seuil=1.5) == 422
    assert status("/simulateur", jeu="inconnu") == 422


def test_forecast_is_consistent():
    f = get("/prevision")
    assert len(f["jours"]) == 7 and len(f["heures"]) == 168
    assert sum(h["prevu"] for h in f["heures"]) == pytest.approx(sum(d["prevu"] for d in f["jours"]))
    assert all(d["bas"] <= d["prevu"] <= d["haut"] for d in f["jours"])
    used = {}
    for e in f["evaluation"]:
        if e["retenue"]:
            used.setdefault((e["grain"], e["horizon"]), set()).add(e["methode"])
    # Une seule méthode par grain et horizon, et la prévision affichée emploie bien celle-là.
    assert len(used) == 6 and all(len(m) == 1 for m in used.values())
    horizons = ["J+1", "J+2 à J+3", "J+2 à J+3"] + ["J+4 à J+7"] * 4
    assert [d["methode"] for d in f["jours"]] == [next(iter(used["jour", h])) for h in horizons]


def test_drift_separates_inputs_predictions_and_performance():
    d = get("/derive")
    assert {v["famille"] for v in d["variables"]} == {"variable", "prediction"}
    for v in d["variables"]:
        for side in (0, 1):
            assert sum(pair[side] for pair in v["repartition"].values()) == pytest.approx(1)
    assert all(w["tickets"] > 0 for w in d["performance"])


# --- Comptes et permissions -------------------------------------------------------------------------
EVERYONE = {"responsable", "analyste", "admin"}
ACCESS = {
    "/meta": EVERYONE, "/overview": EVERYONE, "/tickets": EVERYONE, "/prevision": EVERYONE,
    "/analyse": {"responsable", "analyste"}, "/risques": {"responsable", "analyste"},
    "/simulateur": {"responsable", "analyste"}, "/satisfaction": {"responsable", "analyste"},
    "/equipes": {"responsable"}, "/modeles": EVERYONE, "/derive": EVERYONE, "/qualite": EVERYONE,
    "/supervision": {"analyste", "admin"}, "/comptes": {"admin"},
}


@pytest.mark.parametrize("path", ACCESS)
def test_each_route_is_guarded_by_the_server(path):
    assert Client().status(path) == 401
    assert {r for r in ROLES if as_role(r).status(path) == 200} == ACCESS[path]
    assert {as_role(r).status(path) for r in EVERYONE - ACCESS[path]} <= {403}


def app_database():
    return psycopg2.connect(host=os.environ.get("PGHOST", "postgres"), dbname="resolveiq",
                            user="resolveiq_app", password=os.environ["RESOLVEIQ_APP_PASSWORD"])


@pytest.fixture
def temporary():
    """Nom et mot de passe jetables ; seules les lignes créées par ce test sont retirées ensuite."""
    name, password = f"test.{secrets.token_hex(4)}", secrets.token_urlsafe(16)
    yield name, password
    cnx = app_database()
    with cnx, cnx.cursor() as cur:
        cur.execute("DELETE FROM comptes WHERE identifiant = %s", (name,))
        cur.execute("DELETE FROM connexions WHERE identifiant = %s", (name,))
    cnx.close()


def test_account_life_cycle(temporary):
    name, password = temporary
    admin = as_role("admin")
    assert as_role("analyste").send("POST", "/comptes", identifiant=name, mot_de_passe=password, role="admin") == 403
    assert admin.send("POST", "/comptes", identifiant=name, mot_de_passe="court", role="analyste") == 422
    assert admin.send("POST", "/comptes", identifiant=name, mot_de_passe=password, role="roi") == 422
    assert admin.send("POST", "/comptes", identifiant=name, mot_de_passe=password, role="analyste") == 201
    assert admin.send("POST", "/comptes", identifiant=name, mot_de_passe=password, role="analyste") == 409
    person = Client(name, password)
    assert (person.status("/analyse"), person.status("/equipes")) == (200, 403)
    # Un changement de rôle ferme la session, puis s'applique à la suivante.
    assert admin.send("PATCH", f"/comptes/{name}", role="responsable") == 204
    assert person.status("/analyse") == 401
    person = Client(name, password)
    assert person.status("/equipes") == 200
    changed = secrets.token_urlsafe(16)
    assert person.send("POST", "/mot-de-passe", actuel="faux", nouveau=changed) == 403
    assert person.send("POST", "/mot-de-passe", actuel=password, nouveau=changed) == 204
    assert person.status("/meta") == 401
    person = Client(name, changed)
    assert person.send("DELETE", "/session") == 204 and person.status("/meta") == 401
    assert admin.send("PATCH", f"/comptes/{name}", actif=False) == 204
    assert Client().send("POST", "/session", identifiant=name, mot_de_passe=changed) == 401
    assert admin.send("PATCH", "/comptes/admin", actif=False) == 409     # pas de blocage de soi-même


def test_password_guessing_is_limited(temporary):
    name, password = temporary
    as_role("admin").send("POST", "/comptes", identifiant=name, mot_de_passe=password, role="analyste")
    codes = [Client().send("POST", "/session", identifiant=name, mot_de_passe="faux") for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert Client().send("POST", "/session", identifiant=name, mot_de_passe=password) == 429


def test_login_history_is_purged_after_its_retention(temporary):
    """Une ligne fictive de 181 jours disparaît au prochain essai de connexion ; celle de 179 jours reste."""
    name, _ = temporary
    cnx = app_database()
    with cnx, cnx.cursor() as cur:
        cur.execute("INSERT INTO connexions (le, identifiant, reussie) SELECT now() - make_interval(days => d), %s, true "
                    "FROM unnest(ARRAY[179, 181]) d", (name,))
    assert Client().send("POST", "/session", identifiant=name, mot_de_passe="faux") == 401
    with cnx, cnx.cursor() as cur:
        cur.execute("SELECT count(*), count(*) FILTER (WHERE le < now() - interval '180 days') "
                    "FROM connexions WHERE identifiant = %s", (name,))
        assert cur.fetchone() == (2, 0)      # la ligne de 179 jours et l'essai qui vient d'être fait
    cnx.close()


def test_writes_from_another_site_are_refused():
    assert as_role("admin").send("PATCH", "/comptes/analyste", origin="http://ailleurs.test", actif=False) == 403


def test_passwords_and_tokens_are_never_stored_in_clear():
    as_role("admin")
    cnx = app_database()
    with cnx, cnx.cursor() as cur:
        cur.execute("SELECT mot_de_passe FROM comptes")
        stored = [r[0] for r in cur.fetchall()]
        cur.execute("SELECT empreinte FROM sessions")
        tokens = {r[0] for r in cur.fetchall()}
    cnx.close()
    clear = {os.environ[f"RESOLVEIQ_{r.upper()}_PASSWORD"] for r in ROLES}
    assert not clear & set(stored) and len(set(stored)) == len(stored)
    jar = next(h for h in as_role("admin").opener.handlers if hasattr(h, "cookiejar")).cookiejar
    cookie = next(iter(jar))
    assert cookie.value not in tokens and cookie.has_nonstandard_attr("HttpOnly")
    assert "mot_de_passe" not in json.dumps(as_role("admin").get("/comptes"))


# --- Écrans d'analyse : aucun total ne doit être compté deux fois --------------------------------------
def test_analysis_never_counts_a_ticket_twice():
    for params in ({}, {"month": "2026-11"}, {"month": "2026-11", "category": "Retour"}):
        a = get("/analyse", **params)
        cell = a["cellule"]["tickets"]
        assert sum(p["tickets"] for p in a["priorites"]) == cell
        assert sum(s["tickets"] for s in a["statuts"]) == cell
        assert sum(c["tickets"] for c in a["creneaux"]) == cell
        if "category" not in params:
            assert sum(c["tickets"] for c in a["categories"]) == cell
            assert sum(c["tickets"] for c in a["croisement"]) == cell
    assert sum(m["tickets"] for m in get("/analyse")["mois"]) == get("/analyse")["cellule"]["tickets"]
    assert status("/analyse", month="2026-13") == 422


def test_risks_cover_the_open_queue():
    r, niveaux = get("/risques"), get("/tickets", size=5)["niveaux"]
    total = r["en_cours_de_delai"]
    assert sum(c["tickets"] for c in r["matrice"]) == total["tickets"] == sum(c["tickets"] for c in r["categories"])
    assert sum(c["attendus"] for c in r["matrice"]) == pytest.approx(total["attendus"])
    assert r["hors_delai"] == niveaux["hors_delai"]


def test_teams_and_satisfaction_match_the_facts():
    t = get("/equipes")
    assert sum(c["tickets"] for c in t["conseillers"]) == t["equipe"]["tickets"]
    assert all(0 <= c["respect_attendu"] <= 1 and c["marge"] > 0 for c in t["conseillers"])
    s = get("/satisfaction", months=12)
    answers = s["ensemble"]["reponses"]
    for group in ("notes", "mois", "categories", "sla", "reouverture"):
        assert sum(g["reponses"] for g in s[group]) == answers
    mean = sum(n["note"] * n["reponses"] for n in s["notes"]) / answers
    assert s["ensemble"]["note"] == pytest.approx(mean, abs=1e-6)


def test_supervision_probes_functions_not_ports():
    s = as_role("admin").get("/supervision")
    assert {c["nom"] for c in s["composants"]} >= {"PostgreSQL", "Debezium", "Kafka", "Spark", "Airflow", "MLflow",
                                                    "Grafana"}
    assert all(c["preuve"] for c in s["composants"])
