"""Évaluation des stratégies de classement par rejeu de l'historique, heure par heure.

HYPOTHÈSES : chaque heure ouvrée (8 h-20 h UTC), l'équipe peut anticiper `capacity` tickets encore dans
les délais ; une intervention faite au moins `lead` heures avant l'échéance évite le dépassement qui
aurait eu lieu. Seul l'ordre de choix change d'une stratégie à l'autre. C'est une simulation :
l'effet réel d'une intervention ne peut pas être observé dans des données passées.
"""
import numpy as np
import pandas as pd

from decision.priority import STRATEGIES, ranking_key, updated_risk

COMPARISON_WEIGHTS = {"Élevée": 3, "Normale": 2, "Basse": 1}


def replay(tickets: pd.DataFrame, model: dict, capacity: int, strategy: str, lead: float) -> dict:
    """`tickets` : created, due, resolved, taken (heures), score, priority, breached."""
    t = {c: tickets[c].to_numpy() for c in tickets}
    weight = np.array([COMPARISON_WEIGHTS[p] for p in t["priority"]], float)
    done = np.zeros(len(tickets), bool)
    first = int(np.ceil(t["created"].min())) + 48      # 48 h de mise en régime de la file
    for hour in range(first, int(t["due"].max())):
        if not 8 <= hour % 24 < 20:
            continue
        c = np.flatnonzero((t["created"] <= hour) & (t["resolved"] > hour) & ~done
                           & (t["due"] - hour >= lead))
        if not len(c):
            continue
        sla = t["due"][c] - t["created"][c]
        risk = updated_risk(model, t["score"][c], (hour - t["created"][c]) / sla,
                            t["taken"][c] <= hour, t["priority"][c])
        key = ranking_key(strategy, t["created"][c], t["due"][c] - hour, t["score"][c], risk,
                          t["priority"][c], COMPARISON_WEIGHTS)
        done[c[np.argsort(key, kind="stable")[:capacity]]] = True
    avoided, total = int(t["breached"][done].sum()), int(t["breached"].sum())
    return {"strategie": strategy, "capacite_heure": capacity, "interventions": int(done.sum()),
            "depassements_evites": avoided, "depassements_total": total,
            "precision_interventions": avoided / max(1, int(done.sum())),
            "part_evitee": avoided / max(1, total),
            "part_evitee_ponderee": float((weight * t["breached"])[done].sum()
                                          / max(1, (weight * t["breached"]).sum()))}


def compare(tickets: pd.DataFrame, model: dict, lead: float, capacities=(1, 2, 4)) -> list[dict]:
    return [replay(tickets, model, c, s, lead) for c in capacities for s in STRATEGIES]
