"""Intégration : l'API interrogée contre la base publiée, en lecture seule.

À lancer par scripts/test.ps1, plateforme démarrée. Les totaux sont
recalculés ici par d'autres requêtes que celles de l'API.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request

import pytest

if not os.environ.get("RESOLVEIQ_DB_PASSWORD"):
    pytest.skip("base ResolveIQ non configurée", allow_module_level=True)

import psycopg2  # noqa: E402

from api.store import rows  # noqa: E402

BASE = os.environ.get("RESOLVEIQ_URL", "http://127.0.0.1:8000")


def get(path, **params):
    url = f"{BASE}/api{path}?{urllib.parse.urlencode(params, doseq=True)}"
    with urllib.request.urlopen(url, timeout=15) as response:
        return json.load(response)


def status(path, **params):
    try:
        get(path, **params)
        return 200
    except urllib.error.HTTPError as error:
        return error.code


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
