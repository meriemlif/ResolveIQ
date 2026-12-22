"""Priorisation, seuils et file de l'API : fonctions pures, sans base de données."""
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd
import pytest

from decision.backtest import replay
from decision.priority import LANDMARK, LEVELS, Rules, action, level, updated_risk

RULES = Rules(high=.6, watch=.2, window=4, lead=1, weights={"Élevée": 1, "Normale": 1, "Basse": 1})
# Risque qui croît avec le risque initial et le délai consommé, et baisse une fois pris en charge.
MODEL = {"coefficients": [1, 2, 0, -1] + [0] * (len(LANDMARK) - 4), "intercept": 0}


@pytest.mark.parametrize("remaining, risk, verdict, reopened, expected", [
    (-1, None, 1, False, "hors_delai"),
    (0, .9, None, False, "hors_delai"),
    (4, .6, None, False, "immediate"),        # bornes incluses
    (4.01, .6, None, False, "eleve"),
    (1, .59, None, False, "surveiller"),
    (30, .2, None, False, "surveiller"),
    (30, .19, None, False, "normal"),
    (30, None, None, False, "surveiller"),    # sans score : jamais « normal »
    (-5, None, 0, True, "surveiller"),        # rouvert après une première réponse dans les délais
    (-5, None, 0, False, "normal"),
])
def test_levels(remaining, risk, verdict, reopened, expected):
    assert level(RULES, remaining, risk, verdict, reopened) == expected


def test_every_level_has_an_action():
    for name in LEVELS:
        assert action(name, True, False, None) and action(name, False, False, None)


def test_updated_risk_matches_the_logistic_formula():
    risk = updated_risk(MODEL, [.5, .5, .5], [0, .5, .5], [False, False, True], ["Basse"] * 3)
    assert risk == pytest.approx([.5, 1 / (1 + np.exp(-1)), .5])


def test_replay_counts_only_breaches_really_avoided():
    # Deux tickets ouverts en même temps, une intervention par heure ouvrée.
    base = 24 * 100.0
    old = {"created": base, "due": base + 24, "resolved": base + 1, "taken": base, "score": .1,
           "priority": "Normale", "breached": 0}
    t0 = base + 57     # 9 h, après les 48 h de mise en régime
    late = {"created": t0, "due": t0 + 8, "resolved": t0 + 12, "taken": 1e12, "score": .9,
            "priority": "Élevée", "breached": 1}
    fine = {"created": t0, "due": t0 + 8, "resolved": t0 + 3, "taken": 1e12, "score": .1,
            "priority": "Élevée", "breached": 0}
    result = replay(pd.DataFrame([old, fine, late]), MODEL, 1, "Risque actualisé", 1)
    assert result["depassements_evites"] == result["depassements_total"] == 1
    # Types natifs : Spark refuse les nombres NumPy à la publication.
    assert {type(v) for v in result.values()} <= {str, int, float}
    assert result["interventions"] == 2       # puis le second, encore ouvert l'heure suivante
    # Un ticket à moins d'une heure de l'échéance ne peut plus être sauvé.
    tight = {**late, "created": t0 - .5, "due": t0 + .5}
    assert replay(pd.DataFrame([old, tight]), MODEL, 1, "Risque actualisé", 1)["interventions"] == 0


NOW = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)


def ticket(i, **changes):
    return {"ticket_id": i, "category": "Livraison", "initial_priority": "Normale",
            "current_priority": "Normale", "status": "Ouvert", "channel": "web", "agent_id": None,
            "created_at": NOW - timedelta(hours=12), "first_taken_at": None, "updated_at": NOW,
            "sla_hours": 24, "sla_due_at": NOW + timedelta(hours=12), "first_resolved_at": None,
            "sla_breached": None, "reopen_count": 0, "ingestion_path": "batch", "risk_score": .5,
            "threshold": .3, "model_version": "3", "model_name": "m", "predicted_at": NOW, **changes}


def evaluated(*tickets):
    from api import queue

    landmark = {**MODEL, "seuil_eleve": .6, "seuil_surveillance": .2}
    return queue.evaluate(list(tickets), landmark, NOW)


def test_queue_orders_by_level_then_risk_and_counts_every_ticket():
    from api import queue

    found = evaluated(
        ticket(1, risk_score=.01), ticket(2, risk_score=.7), ticket(3, risk_score=.9),
        ticket(4, sla_due_at=NOW - timedelta(hours=1)), ticket(5, sla_due_at=NOW - timedelta(hours=9)),
        ticket(6, sla_due_at=NOW + timedelta(hours=2)), ticket(7, risk_score=None),
        ticket(8, first_resolved_at=NOW - timedelta(hours=13), reopen_count=1))
    by_id = {t["id"]: t for t in found}
    assert [t["id"] for t in queue.order(found)][:5] == [5, 4, 6, 3, 2]
    assert sum(queue.counts(found).values()) == len(found) == 8
    assert by_id[7]["niveau"] == "surveiller" and by_id[7]["risque_actualise"] is None
    assert by_id[8]["niveau"] == "surveiller" and by_id[8]["heures_restantes"] is None
    assert by_id[4]["risque_actualise"] is None     # plus rien à prédire : le verdict est connu
    assert queue.evaluate([], {}, NOW) == []


def test_constrained_cost_is_not_the_first_feasible_threshold():
    from decision.simulate import constrained_threshold

    policy = dict(daily_capacity=5, cost_false_negative=3, cost_false_positive=1)
    points = [dict(seuil=.2, vp=6, fp=1, fn=0), dict(seuil=.4, vp=4, fp=1, fn=2),
              dict(seuil=.6, vp=4, fp=0, fn=2)]
    assert constrained_threshold(points, 1, policy) == .6
    assert constrained_threshold(points, 2, policy) == .2
    assert constrained_threshold(points, .5, policy) is None


def test_reopened_ticket_keeps_first_resolution_verdict():
    for delay, verdict in [(0, 0), (1, 1)]:
        t, = evaluated(ticket(1, sla_due_at=NOW - timedelta(hours=2),
                              first_resolved_at=NOW - timedelta(hours=2 - delay), reopen_count=1))
        assert t["sla_verdict"] == verdict and t["rouvert"]
        assert t["risque_actualise"] is None and t["heures_restantes"] is None


def test_live_heartbeat_cannot_hide_stale_gold(monkeypatch):
    from api import overview

    monkeypatch.setattr(overview, "cached", lambda key, seconds, load: load())
    results = iter([{"calcule_le": NOW - timedelta(hours=2)}, {"beat_at": NOW}, {}, {"n": NOW}])
    monkeypatch.setattr(overview, "one", lambda sql: next(results))
    status = overview.freshness()
    assert status["flux_actif"] and status["etat"] == "obsolete"


def test_unknown_latest_offset_is_not_negative_lag(monkeypatch):
    from api import technical

    monkeypatch.setattr(technical, "beat", lambda: ({"kafka": {"dernier": 0, "position": 15463}}, True))
    assert technical.kafka()[0] == "inconnu"


def test_queue_filters():
    from api import queue

    found = evaluated(ticket(10, agent_id=4), ticket(110, category="Retour"),
                      ticket(12, sla_due_at=NOW + timedelta(hours=1)),
                      ticket(13, sla_due_at=NOW - timedelta(hours=1)))
    ids = lambda **k: [t["id"] for t in queue.select(found, **k)]
    assert ids(search="1") == [10, 110, 12, 13] and ids(search="110") == [110]
    assert ids(categories=["Retour"]) == [110]
    assert ids(within=2) == [12]                    # un ticket hors délai n'a plus de temps restant
    assert 10 not in ids(unassigned=True)


def test_live_activity_follows_the_history_distribution():
    """Le flux de fond doit décrire la même entreprise que l'historique."""
    from data_generator import generate_history as g
    from data_generator.live_activity import Demand, plan, skills

    as_of = 1_797_681_600.0
    demand = Demand({"as_of": "2026-12-19T12:00:00+00:00", "seed": 42, "tickets_requested": 100_000}, as_of)
    tables = g.build(20_000, 42, as_of, 540)
    t, events = tables["tickets"], tables["ticket_events"]
    # `resolved_at` et `priority` sont les valeurs finales : on écarte les tickets où elles ont changé.
    changed = events[events["action"].isin(["rouvert par le client", "priorité modifiée"])]["ticket_id"]
    t = t[t["resolved_at"].notna() & ~t["id"].isin(changed)]
    created, resolved = pd.to_datetime(t["created_at"]), pd.to_datetime(t["resolved_at"])
    real = (resolved - created).dt.total_seconds() / 3600
    skill = skills(42)
    simulated = np.array([
        plan(int(i), c.timestamp(), cat, p, ch, demand, skill)["duration"]
        for i, c, cat, p, ch in zip(t["id"], created, t["category"], t["priority"], t["channel"])])
    for q in (.25, .5, .75):
        assert np.quantile(simulated, q) == pytest.approx(real.quantile(q), rel=.08)
    assert demand.rate[:540 * 24].sum() == pytest.approx(100_000)


def test_explanation_recovers_the_score_and_isolates_load_from_priority():
    import math

    from decision.explain import explain
    document = {
        "reference": -0.4,
        "categories": {"category": {"poids": {"Retour": 0.5, "Compte": -0.3}, "reference": 0.1},
                       "initial_priority": {"poids": {"Élevée": 0.8, "Basse": -0.2}, "reference": 0.3}},
        "numeriques": {"log_description": {"poids": -0.1, "moyenne": 4.0}},
        "croisees": {"open_tickets": {"poids": {"Élevée": 0.01, "Basse": 0.002}, "moyenne": 200.0,
                                      "reference": 0.01 * 60 + 0.002 * 140}}}
    ticket = {"category": "Retour", "initial_priority": "Élevée", "description_length": 99,
              "open_tickets": 250}
    found = explain(document, ticket)
    # Calcul direct, sans décomposition : ordonnée brute + coefficients × variables.
    direct = ((-0.4 - 0.1 - 0.3 + 0.1 * 4.0 - 0.88) + 0.5 + 0.8 - 0.1 * math.log1p(99) + 0.01 * 250)
    assert found["log_odds"] == pytest.approx(direct)
    assert found["risque"] == pytest.approx(1 / (1 + math.exp(-direct)))
    assert found["contributions"]["file"] == pytest.approx(0.01 * 50)
    at_average = explain(document, {**ticket, "open_tickets": 200})
    assert at_average["contributions"]["file"] == 0
    assert at_average["contributions"]["priorite"] == pytest.approx(found["contributions"]["priorite"])


def test_simulation_follows_its_hypotheses():
    from decision.simulate import outcome, projection, thresholds
    points = [{"seuil": 0.0, "vp": 10, "fp": 30, "fn": 0, "vn": 0},
              {"seuil": 0.5, "vp": 8, "fp": 4, "fn": 2, "vn": 26},
              {"seuil": 1.0, "vp": 0, "fp": 0, "fn": 10, "vn": 30}]
    h = {"recall_target": .9, "precision_target": .6, "daily_capacity": 6,
         "cost_false_negative": 3, "cost_false_positive": 1}
    assert thresholds(points, 2, h) == {"f1": .5, "rappel": 0, "precision": .5, "capacite": .5, "cout": .5}
    assert thresholds(points, 2, {**h, "cost_false_negative": 100})["cout"] == 0
    assert thresholds(points, 2, {**h, "daily_capacity": 5})["capacite"] == 1
    middle = outcome(points[1], 2, h)
    assert (middle["signales"], middle["cout"], middle["tient_dans_capacite"]) == (12, 10, True)
    tickets = [{"sla_verdict": None, "risque_initial": .6, "risque_actualise": .9},
               {"sla_verdict": None, "risque_initial": .2, "risque_actualise": .1},
               {"sla_verdict": 1, "risque_initial": .9, "risque_actualise": None}]
    assert projection(tickets, .5) == {
        "en_attente": 2, "signales": 1, "depassements_attendus_signales": .9,
        "depassements_attendus_total": 1.0}
