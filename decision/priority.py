"""Priorisation des tickets ouverts : règles uniques pour l'API et pour l'évaluation historique.

Trois notions, jamais confondues :
- risque INITIAL : probabilité du modèle MLlib à la création, figée ;
- risque ACTUALISÉ : probabilité d'un second modèle MLlib (« landmark »), sachant que le ticket est
  toujours ouvert après une partie de son délai, et qu'il a été pris en charge ou non ;
- NIVEAU d'urgence : règle métier déterministe, qui n'est pas une probabilité.
"""
from dataclasses import dataclass

import numpy as np

PRIORITIES = ("Basse", "Normale", "Élevée")
# Ordre des variables du modèle de risque actualisé.
LANDMARK = ["logit", "ecoule", "ecoule2", "pris", "pris_ecoule", "logit_ecoule", "logit_pris",
            "normale", "normale_ecoule", "normale_pris", "elevee", "elevee_ecoule", "elevee_pris"]
LEVELS = ("hors_delai", "immediate", "eleve", "surveiller", "normal")
STRATEGIES = ("Ancienneté (FIFO)", "Priorité métier", "Échéance la plus proche", "Risque initial",
              "Risque actualisé", "Risque actualisé × priorité")


def landmark_features(score, elapsed, taken, priority) -> np.ndarray:
    """Une ligne par ticket ; `elapsed` est la part du délai SLA déjà consommée (0 à 1)."""
    s = np.clip(np.asarray(score, float), 1e-6, 1 - 1e-6)
    f, k = np.asarray(elapsed, float), np.asarray(taken, float)
    p, z = np.asarray(priority), np.log(s / (1 - s))
    columns = [z, f, f ** 2, k, k * f, z * f, z * k]
    for name in PRIORITIES[1:]:
        g = (p == name).astype(float)
        columns += [g, g * f, g * k]
    return np.column_stack(columns)


def updated_risk(model: dict, score, elapsed, taken, priority) -> np.ndarray:
    """Applique la régression logistique apprise par Spark (coefficients publiés)."""
    margin = landmark_features(score, elapsed, taken, priority) @ np.array(model["coefficients"])
    return 1 / (1 + np.exp(-(margin + model["intercept"])))


@dataclass(frozen=True)
class Rules:
    high: float            # risque actualisé à partir duquel on intervient
    watch: float           # risque actualisé à partir duquel on surveille
    window: float          # heures avant l'échéance : fenêtre d'intervention immédiate
    lead: float            # heures nécessaires pour agir
    weights: dict


def level(rules: Rules, remaining: float, risk: float | None, verdict: int | None,
          reopened: bool) -> str:
    """Niveau d'urgence. `verdict` : SLA déjà jugé (0 respecté, 1 dépassé) ou None."""
    if verdict == 0:                       # rouvert après une première réponse dans les délais
        return "surveiller" if reopened else "normal"
    if verdict == 1 or remaining <= 0:
        return "hors_delai"
    if risk is None:
        return "surveiller"                # pas encore évalué : ne jamais le dire « normal »
    if risk >= rules.high:
        return "immediate" if remaining <= rules.window else "eleve"
    return "surveiller" if risk >= rules.watch else "normal"


def action(lvl: str, taken: bool, reopened: bool, verdict: int | None) -> str:
    """Action suggérée : règle explicite, affichée telle quelle dans l'application."""
    if reopened:
        return "Répondre au client qui a rouvert le ticket"
    if lvl == "hors_delai":
        return "Prévenir le client et conclure" if taken else "Affecter et prévenir le client"
    if lvl == "immediate":
        return "Relancer le conseiller" if taken else "Affecter maintenant"
    if lvl == "eleve":
        return "Vérifier l'avancement" if taken else "Affecter en priorité"
    if lvl == "surveiller":
        return "Contrôler avant mi-délai"
    return "Suivre le traitement normal"


def ranking_key(strategy: str, created, remaining, score, risk, priority, weights) -> np.ndarray:
    """Clé de tri croissante : le premier ticket est celui à traiter d'abord."""
    rank = np.array([2 - PRIORITIES.index(p) for p in priority], float)
    if strategy == "Ancienneté (FIFO)":
        return np.asarray(created, float)
    if strategy == "Priorité métier":
        return rank * 1e7 + np.asarray(created, float)
    if strategy == "Échéance la plus proche":
        return np.asarray(remaining, float)
    if strategy == "Risque initial":
        return -np.asarray(score, float)
    if strategy == "Risque actualisé":
        return -np.asarray(risk, float)
    if strategy == "Risque actualisé × priorité":
        return -np.asarray(risk, float) * np.array([weights[p] for p in priority], float)
    raise ValueError(strategy)
