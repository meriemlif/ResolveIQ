"""Calculs de seuil communs à l'entraînement et au simulateur, à partir des matrices de confusion.

`points` : une matrice (vp, fp, fn, vn) par seuil, de 0,00 à 1,00, dans l'ordre croissant.
"""


def rates(c: dict) -> dict:
    tp, fp, fn, tn = c["vp"], c["fp"], c["fn"], c["vn"]
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / (tp + fn) if tp + fn else 0.0
    return {"accuracy": (tp + tn) / max(1, tp + fp + fn + tn), "precision": precision,
            "recall": recall,
            "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0}


def cost(c: dict, hypotheses: dict) -> float:
    return hypotheses["cost_false_negative"] * c["fn"] + hypotheses["cost_false_positive"] * c["fp"]


def constrained_threshold(validation: list[dict], days: float, policy: dict) -> float | None:
    """Coût minimal sous plafond MOYEN. En cas d'égalité, préférer moins d'oublis."""
    if days <= 0:
        raise ValueError("Durée de validation non positive")
    feasible = (p for p in validation if p["vp"] + p["fp"] <= days * policy["daily_capacity"])
    best = min(feasible, key=lambda p: (cost(p, policy), p["fn"], p["fp"], p["seuil"]), default=None)
    return None if best is None else best["seuil"]


def thresholds(points: list[dict], days: float, c: dict) -> dict[str, float]:
    """Seuil retenu par chaque stratégie, à calculer sur la VALIDATION."""
    def first(keep, default):
        return next((p["seuil"] for p in points if keep(p)), default)

    useful = [p for p in points if p["vp"] + p["fp"]]
    return {
        "f1": max(useful, key=lambda p: rates(p)["f1"])["seuil"],
        "rappel": max((p["seuil"] for p in points if rates(p)["recall"] >= c["recall_target"]),
                      default=0.0),
        "precision": first(lambda p: p["vp"] + p["fp"] and rates(p)["precision"]
                           >= c["precision_target"], 1.0),
        "capacite": first(lambda p: (p["vp"] + p["fp"]) / days <= c["daily_capacity"], 1.0),
        "cout": min(points, key=lambda p: cost(p, c))["seuil"],
    }


def outcome(point: dict, days: float, hypotheses: dict) -> dict:
    """Conséquences d'un seuil sur des tickets dont le verdict est connu."""
    flagged = point["vp"] + point["fp"]
    return {**point, **rates(point), "signales": flagged, "signales_par_jour": flagged / days,
            "cout": cost(point, hypotheses),
            "tient_dans_capacite": flagged / days <= hypotheses["daily_capacity"]}


def projection(tickets: list[dict], threshold: float) -> dict:
    """Tickets encore ouverts et sans verdict : des effectifs et une estimation, jamais un résultat."""
    pending = [t for t in tickets if t["sla_verdict"] is None and t["risque_initial"] is not None]
    flagged = [t for t in pending if t["risque_initial"] >= threshold]
    return {"en_attente": len(pending), "signales": len(flagged),
            "depassements_attendus_signales": sum(t["risque_actualise"] for t in flagged),
            "depassements_attendus_total": sum(t["risque_actualise"] for t in pending)}
