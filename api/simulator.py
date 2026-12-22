"""Simulateur What-if. Deux volets jamais mélangés : historique (verdict connu) et projection."""
from datetime import datetime

from api import queue
from api.store import Unavailable, cached, conf, rows
from decision.simulate import constrained_threshold, outcome, projection, thresholds

SETS = ("validation", "test", "réserve")


def duration(parameters: dict, jeu: str) -> float:
    """Jours couverts par le jeu : sert aux volumes quotidiens. Le jeu réservé suit la période de test."""
    spans = (parameters["folds"] if jeu == "validation"
             else [[parameters["test_from"], parameters["test_to"]]])
    return sum((datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds() / 86400
               for a, b in spans)


def points(model_name: str, jeu: str) -> list[dict]:
    return cached(("courbe", model_name, jeu), 60, lambda: rows(
        """SELECT seuil, vp, fp, fn, vn FROM serving.ml_courbes
           WHERE modele = %(modele)s AND jeu = %(jeu)s ORDER BY seuil""",
        {"modele": model_name, "jeu": jeu}))


def available(parameters: dict) -> list[str]:
    """Jeux mesurés pour la version active. Après une mise en service, le jeu réservé doit être remesuré."""
    evaluated = cached("jeux", 60, lambda: rows("SELECT jeu, version FROM serving.ml_evaluation WHERE retenu"))
    found = {r["jeu"] for r in evaluated if r["version"] == parameters["version"]}
    return [s for s in SETS if s in found]


def simulate(jeu: str | None, threshold: float | None, capacity: int | None,
             miss: float | None, false_alarm: float | None) -> dict:
    parameters, d = queue.model(), conf()["decision"]
    sets = available(parameters)
    if not sets:
        raise Unavailable("Aucune évaluation n'est publiée pour la version en service.")
    jeu = jeu if jeu in sets else sets[0]
    hypotheses = {
        "recall_target": d["recall_target"], "precision_target": d["precision_target"],
        "daily_capacity": capacity or d["daily_capacity"],
        "cost_false_negative": d["cost_false_negative"] if miss is None else miss,
        "cost_false_positive": d["cost_false_positive"] if false_alarm is None else false_alarm}
    active = parameters["threshold"]
    chosen = round(active if threshold is None else threshold, 2)
    days, curve = duration(parameters, jeu), points(parameters["name"], jeu)
    at = {round(p["seuil"], 2): p for p in curve}
    # Les seuils des scénarios viennent toujours de la validation, puis sont mesurés sur `jeu`.
    validation = points(parameters["name"], "validation")
    validation_days = duration(parameters, "validation")
    options = thresholds(validation, validation_days, hypotheses)
    constrained = constrained_threshold(validation, validation_days, hypotheses)
    if constrained is not None:
        options["cout_capacite"] = constrained
    tickets = queue.current()
    return {
        "modele": {"nom": parameters["name"], "version": parameters["version"]},
        "jeux": sets, "seuil_actuel": active, "seuil_simule": chosen,
        "hypotheses": {"capacite": hypotheses["daily_capacity"],
                       "cout_fn": hypotheses["cost_false_negative"],
                       "cout_fp": hypotheses["cost_false_positive"],
                       "rappel_cible": d["recall_target"], "precision_cible": d["precision_target"]},
        "historique": {
            "jeu": jeu, "jours": days, "tickets": sum(curve[0][k] for k in ("vp", "fp", "fn", "vn")),
            "actuel": outcome(at[round(active, 2)], days, hypotheses),
            "simule": outcome(at[chosen], days, hypotheses),
            "courbe": [outcome(p, days, hypotheses) for p in curve],
            "scenarios": [{"scenario": name, **outcome(at[round(value, 2)], days, hypotheses)}
                          for name, value in options.items()]},
        "projection": {"actuel": projection(tickets, active), "simule": projection(tickets, chosen)},
        "priorisation": cached(("priorisation", jeu), 60, lambda: rows(
            """SELECT strategie, capacite_heure, interventions, depassements_evites, depassements_total,
                      precision_interventions, part_evitee, part_evitee_ponderee
               FROM serving.ml_priorisation WHERE jeu = %(jeu)s
               ORDER BY capacite_heure, precision_interventions DESC""", {"jeu": jeu})),
    }
