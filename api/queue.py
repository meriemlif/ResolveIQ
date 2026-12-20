"""File des tickets ouverts : risque actualisé et niveau d'urgence, calculés à l'instant de la lecture."""
import json
from collections import Counter
from datetime import datetime, timezone

import numpy as np

from api.store import cached, conf, rows
from decision.priority import LEVELS, Rules, action, level, updated_risk

LEVEL_RANK = {name: i for i, name in enumerate(LEVELS)}
SORTS = ("urgence", "echeance", "risque", "risque_initial", "creation")


def model() -> dict:
    """Paramètres publiés par le dernier entraînement (coefficients, seuils, périodes)."""
    return cached("model", 30, lambda: json.loads(
        rows("SELECT parametres FROM serving.ml_parametres")[0]["parametres"]))


def rules(parameters: dict) -> Rules:
    d = conf()["decision"]
    return Rules(parameters["seuil_eleve"], parameters["seuil_surveillance"],
                 d["immediate_window_hours"], d["action_lead_hours"], d["priority_weights"])


def evaluate(tickets: list[dict], landmark: dict, now: datetime) -> list[dict]:
    """Complète chaque ticket. Fonction pure : testée sans base de données."""
    if not tickets:
        return []
    r, out = rules(landmark), []
    elapsed = np.array([(now - t["created_at"]).total_seconds() / 3600 / t["sla_hours"] for t in tickets])
    score = np.array([0.5 if t["risk_score"] is None else t["risk_score"] for t in tickets])
    taken = np.array([t["first_taken_at"] is not None for t in tickets])
    risk = updated_risk(landmark, score, np.clip(elapsed, 0, 1), taken,
                        [t["initial_priority"] for t in tickets])
    for t, p, f in zip(tickets, risk, elapsed):
        remaining = (t["sla_due_at"] - now).total_seconds() / 3600
        # Le SLA porte sur la première réponse : une fois donnée, son verdict ne change plus.
        answered = t["first_resolved_at"] is not None
        verdict = (int(t["first_resolved_at"] > t["sla_due_at"]) if answered
                   else 1 if remaining <= 0 else None)
        reopened = answered and t["reopen_count"] > 0
        live = None if verdict is not None or t["risk_score"] is None else float(p)
        lvl = level(r, remaining, live, 0 if answered else verdict, reopened)
        out.append({
            "id": t["ticket_id"], "categorie": t["category"], "priorite": t["initial_priority"],
            "priorite_actuelle": t["current_priority"], "statut": t["status"], "canal": t["channel"],
            "conseiller": t["agent_id"], "cree_le": t["created_at"], "echeance": t["sla_due_at"],
            "pris_en_charge_le": t["first_taken_at"], "sla_heures": t["sla_hours"],
            "ecoule": float(f), "heures_restantes": None if answered else remaining,
            "risque_initial": t["risk_score"], "risque_actualise": live,
            "sla_verdict": verdict, "rouvert": reopened, "niveau": lvl,
            "action": action(lvl, bool(t["first_taken_at"]), reopened, verdict),
            "source": t["ingestion_path"], "modele": t["model_name"],
            "modele_version": t["model_version"], "evalue_le": t["predicted_at"],
            "_variables": t.get("features"),
            "_rang": -(live or 0) * r.weights[t["initial_priority"]]})
    return out


def current(now: datetime | None = None) -> list[dict]:
    tickets = cached("open", 10, lambda: rows("SELECT * FROM serving.tickets_ouverts"))
    return evaluate(tickets, model()["landmark"], now or datetime.now(timezone.utc))


def select(tickets: list[dict], categories=(), priorities=(), statuses=(), search: str = "",
           within: float | None = None, risk_min: float | None = None, unassigned: bool = False) -> list[dict]:
    def keep(t):
        return ((not categories or t["categorie"] in categories)
                and (not priorities or t["priorite"] in priorities)
                and (not statuses or t["statut"] in statuses)
                and (not search or search in str(t["id"]))
                and (within is None or (t["heures_restantes"] is not None
                                        and 0 < t["heures_restantes"] <= within))
                and (risk_min is None or (t["risque_actualise"] or 0) >= risk_min)
                and (not unassigned or t["conseiller"] is None))
    return [t for t in tickets if keep(t)]


def order(tickets: list[dict], by: str = "urgence", descending: bool = False) -> list[dict]:
    late = float("inf")
    keys = {
        # Niveau d'abord ; hors délai : le retard le plus long ; sinon le risque actualisé.
        "urgence": lambda t: (LEVEL_RANK[t["niveau"]],
                              t["heures_restantes"] if t["niveau"] == "hors_delai" else t["_rang"],
                              t["id"]),
        "echeance": lambda t: (late if t["heures_restantes"] is None else t["heures_restantes"], t["id"]),
        "risque": lambda t: (-1 if t["risque_actualise"] is None else t["risque_actualise"], t["id"]),
        "risque_initial": lambda t: (-1 if t["risque_initial"] is None else t["risque_initial"], t["id"]),
        "creation": lambda t: (t["cree_le"], t["id"])}
    return sorted(tickets, key=keys[by], reverse=descending)


def counts(tickets: list[dict]) -> dict[str, int]:
    found = Counter(t["niveau"] for t in tickets)
    return {name: found.get(name, 0) for name in LEVELS}


def public(t: dict) -> dict:
    return {k: v for k, v in t.items() if not k.startswith("_")}
