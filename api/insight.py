"""Prévision de charge et surveillance de la dérive, telles que publiées par Spark."""
import json

from api.store import cached, rows


def forecast() -> dict:
    load = lambda name, order: cached(("prevision", name), 60, lambda: rows(
        f"SELECT * FROM serving.{name} ORDER BY {order}"))   # noms internes fixes, jamais saisis
    days = load("prevision_jour", "jour")
    first = days[0] if days else {}
    return {"origine": first.get("origine"), "methode": first.get("methode"),
            "seuil_forte_charge": first.get("seuil_forte_charge"),
            "couverture_test": first.get("couverture_test"),
            "jours": [{k: d[k] for k in ("jour", "prevu", "bas", "haut", "forte_charge")} for d in days],
            "heures": load("prevision_heure", "heure"), "suivi": load("prevision_suivi", "jour"),
            "evaluation": load("prevision_evaluation", "jeu, grain, wape")}


def drift() -> dict:
    variables = cached("derive_variables", 60, lambda: rows(
        "SELECT * FROM serving.derive_variables ORDER BY famille DESC, psi DESC"))
    weeks = cached("derive_performance", 60, lambda: rows(
        "SELECT * FROM serving.derive_performance ORDER BY debut"))
    return {"variables": [{**v, "repartition": json.loads(v["repartition"])} for v in variables],
            "performance": weeks}
