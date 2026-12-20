"""Fiche d'un ticket ouvert : situation, historique et explication vérifiée du risque initial."""
import json
import math

from api import queue
from api.store import cached, rows
from decision.explain import explain, inputs, probability


def explanation(ticket: dict, document: dict | None) -> dict | None:
    """None si l'explication ne correspond pas exactement au score affiché : rien n'est inventé."""
    if not document or not ticket["_variables"] or document["version"] != ticket["modele_version"]:
        return None
    features = json.loads(ticket["_variables"])
    result = explain(document, features)
    if not math.isclose(result["risque"], ticket["risque_initial"], abs_tol=1e-9):
        return None
    x = inputs(features)
    known = {**document["numeriques"], **document["croisees"]}
    # Colonne qui décrit chaque facteur quantitatif (la moyenne n'a de sens que pour ceux-là).
    shown = {"file": "open_tickets", "arrivees": "arrivals_24h", "solde": "net_load_24h",
             "retards_recents": "recent_breach_rate", "rythme_recent": "recent_sla_usage"}
    factors = [{"facteur": name, "log_odds": value,
                # Risque qu'aurait ce ticket si ce seul facteur valait la moyenne.
                "risque_sans": probability(result["log_odds"] - value),
                "valeur": x[shown[name]] if name in shown else None,
                "moyenne": known[shown[name]]["moyenne"] if name in shown else None}
               for name, value in result["contributions"].items()]
    return {"facteurs": sorted(factors, key=lambda f: -abs(f["log_odds"])),
            "risque_moyen": result["risque_moyen"], "log_odds": result["log_odds"],
            "log_odds_moyen": result["log_odds_moyen"],
            "ecart": abs(result["risque"] - ticket["risque_initial"]),
            "variables": {k: features[k] for k in ("hour", "weekday", "description_length",
                                                   "description_missing", "off_hours")}}


def document() -> dict | None:
    found = cached("explication", 60, lambda: rows("SELECT document FROM serving.ml_explication"))
    return json.loads(found[0]["document"]) if found else None


def detail(ticket_id: int) -> dict | None:
    ticket = next((t for t in queue.current() if t["id"] == ticket_id), None)
    if ticket is None:
        return None
    events = rows("""SELECT action, created_at AS date, source FROM serving.evenements_ouverts
                     WHERE ticket_id = %(id)s ORDER BY created_at, event_id""", {"id": ticket_id})
    return {"ticket": queue.public(ticket), "evenements": events,
            "explication": explanation(ticket, document())}
