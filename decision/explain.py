"""Explication exacte d'un score de la régression logistique, sans aucune approximation.

Le document publié par `ml.explain` contient les paramètres du pipeline réellement déployé, ramenés
à l'échelle d'origine des variables. Le score se recalcule donc ici à l'identique :

    log-odds du ticket = log-odds du ticket moyen + somme des contributions

Chaque contribution est un écart au ticket moyen d'apprentissage, en log-odds (et non en points de
probabilité). Les variables croisées avec la priorité sont séparées proprement : l'effet de la charge
est mesuré à priorité donnée, le reste revient à la priorité. La somme reste exacte.
"""
import math

FACTORS = {
    "category": "categorie", "initial_priority": "priorite", "channel": "canal",
    "hour": "heure", "off_hours": "heure", "weekday": "jour", "is_weekend": "jour",
    "open_tickets": "file", "arrivals_24h": "arrivees", "net_load_24h": "solde",
    "recent_breach_rate": "retards_recents", "recent_sla_usage": "rythme_recent",
    "log_description": "description", "description_missing": "description"}


def probability(margin: float) -> float:
    return 1 / (1 + math.exp(-margin)) if margin >= 0 else math.exp(margin) / (1 + math.exp(margin))


def inputs(features: dict) -> dict:
    return {**features, "log_description": math.log1p(features["description_length"])}


def explain(document: dict, features: dict) -> dict:
    """Contributions par facteur, log-odds du ticket et du ticket moyen."""
    x, priority = inputs(features), features["initial_priority"]
    total = {factor: 0.0 for factor in FACTORS.values()}
    for column, c in document["categories"].items():
        total[FACTORS[column]] += c["poids"].get(str(x[column]), 0.0) - c["reference"]
    for column, n in document["numeriques"].items():
        total[FACTORS[column]] += n["poids"] * (x[column] - n["moyenne"])
    for column, c in document["croisees"].items():
        weight = c["poids"].get(priority, 0.0)
        total[FACTORS[column]] += weight * (x[column] - c["moyenne"])
        total["priorite"] += weight * c["moyenne"] - c["reference"]
    margin = document["reference"] + sum(total.values())
    return {"contributions": total, "log_odds": margin, "log_odds_moyen": document["reference"],
            "risque": probability(margin), "risque_moyen": probability(document["reference"])}
