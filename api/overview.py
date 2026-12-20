"""Vue d'ensemble : agrégations SQL sur les tables Gold publiées."""
import math
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from api import queue
from api.store import cached, conf, one, rows

WHERE = """(%(categories)s::text[] IS NULL OR category = ANY(%(categories)s))
       AND (%(priorities)s::text[] IS NULL OR priority = ANY(%(priorities)s))"""


def today() -> date:
    return datetime.now(ZoneInfo(conf()["product"]["timezone"])).date()


def ratio(part, total) -> float | None:
    return float(part) / float(total) if total else None


def freshness() -> dict:
    """État mesuré du pipeline. Un flux actif sans nouvel événement reste « à jour »."""
    def load():
        gold = one("SELECT calcule_le FROM serving.kpi_global")["calcule_le"]
        beat = one("SELECT beat_at, now() AS maintenant FROM monitoring.heartbeats "
                   "WHERE component = 'streaming'")
        last = one("SELECT finished_at, events, lag_seconds FROM monitoring.stream_batches "
                   "ORDER BY finished_at DESC LIMIT 1")
        now = one("SELECT now() AS n")["n"]
        running = bool(beat) and now - beat["beat_at"] < timedelta(seconds=120)
        age = (now - gold).total_seconds() / 60
        state = ("a_jour" if running else "obsolete"
                 if age > conf()["product"]["stale_after_minutes"] else "flux_arrete")
        return {"etat": state, "donnees_du": gold, "flux_actif": running,
                "dernier_signe_du_flux": beat.get("beat_at"),
                "dernier_evenement": last.get("finished_at")}
    return cached("freshness", 5, load)


def anomalies(params: dict, day: date) -> list[dict]:
    """Dernier jour complet comparé aux 8 mêmes jours de semaine précédents, par catégorie.

    Volume : écart d'au moins 3 écarts-types (jamais moins que l'aléa de Poisson). Dépassements :
    écart d'au moins 3 erreurs-types du taux, avec 10 échéances au minimum.
    """
    found = rows(f"""
        SELECT category, date, sum(crees)::float8 AS crees, sum(echeances)::float8 AS echeances,
               sum(depassements)::float8 AS depassements
        FROM serving.kpi_flux_jour
        WHERE date = ANY(%(jours)s) AND {WHERE} GROUP BY category, date""",
        {**params, "jours": [day - timedelta(days=7 * i) for i in range(9)]})
    out = []
    for category in sorted({r["category"] for r in found}):
        past = [r for r in found if r["category"] == category and r["date"] != day]
        now = next((r for r in found if r["category"] == category and r["date"] == day), None)
        if now is None or len(past) < 6:
            continue
        usual = sum(r["crees"] for r in past) / len(past)
        spread = math.sqrt(sum((r["crees"] - usual) ** 2 for r in past) / (len(past) - 1))
        z = (now["crees"] - usual) / max(spread, math.sqrt(max(usual, 1)))
        if abs(z) >= 3:
            out.append({"categorie": category, "mesure": "volume", "jour": day, "valeur": now["crees"],
                        "habituel": usual, "ecart": z})
        due, late = (sum(r[c] for r in past) for c in ("echeances", "depassements"))
        if due and now["echeances"] >= 10:
            base = min(max(late / due, .02), .98)
            z = (now["depassements"] / now["echeances"] - base) / math.sqrt(
                base * (1 - base) * (1 / now["echeances"] + 1 / due))
            if z >= 3:
                out.append({"categorie": category, "mesure": "depassements", "jour": day,
                            "valeur": now["depassements"] / now["echeances"], "habituel": late / due,
                            "ecart": z})
    return sorted(out, key=lambda a: -abs(a["ecart"]))


def overview(days: int, categories: list[str], priorities: list[str]) -> dict:
    # Jours COMPLETS uniquement, pour comparer des périodes de même longueur.
    end = today() - timedelta(days=1)
    start = end - timedelta(days=days - 1)
    params = {"categories": categories or None, "priorities": priorities or None,
              "start": start, "end": end, "before": start - timedelta(days=days)}

    def load():
        sums = ", ".join(f"coalesce(sum({c}), 0)::bigint AS {c}"
                         for c in ("crees", "resolus", "echeances", "depassements"))
        periods = {r["actuelle"]: r for r in rows(f"""
            SELECT date >= %(start)s AS actuelle, {sums}, count(DISTINCT date) AS jours
            FROM serving.kpi_flux_jour WHERE date BETWEEN %(before)s AND %(end)s AND {WHERE}
            GROUP BY 1""", params)}
        series = rows(f"""SELECT date AS jour, {sums} FROM serving.kpi_flux_jour
            WHERE date BETWEEN %(start)s AND %(end)s AND {WHERE} GROUP BY date ORDER BY date""", params)
        by_category = rows(f"""SELECT category AS categorie, {sums} FROM serving.kpi_flux_jour
            WHERE date BETWEEN %(start)s AND %(end)s AND {WHERE}
            GROUP BY category ORDER BY sum(depassements) DESC""", params)
        return periods, series, by_category, anomalies(params, end)

    key = ("overview", days, tuple(categories), tuple(priorities), end)
    periods, series, by_category, unusual = cached(key, 15, load)
    now, before = periods.get(True), periods.get(False)
    respected = lambda p: ratio(p["echeances"] - p["depassements"], p["echeances"]) if p else None
    # La comparaison n'est donnée que si la période précédente est entièrement couverte.
    comparable = bool(before) and before["jours"] >= days
    open_tickets = queue.select(queue.current(), categories, priorities)
    levels = queue.counts(open_tickets)
    deadlines = [{"heure": h, "a_risque": 0, "autres": 0} for h in range(12)]
    for t in open_tickets:
        left = t["heures_restantes"]
        if left is not None and 0 < left < 12:
            at_risk = t["niveau"] in ("immediate", "eleve")
            deadlines[int(left)]["a_risque" if at_risk else "autres"] += 1
    urgent = queue.order([t for t in open_tickets if t["niveau"] in ("hors_delai", "immediate", "eleve")])
    actionable = [t for t in urgent if t["niveau"] != "hors_delai"]
    return {
        "periode": {"jours": days, "debut": start, "fin": end},
        "file": {"ouverts": len(open_tickets), "niveaux": levels,
                 "a_traiter": levels["immediate"] + levels["eleve"],
                 "non_affectes": sum(t["conseiller"] is None for t in open_tickets)},
        "sla": {"taux": respected(now), "echeances": now["echeances"] if now else 0,
                "depassements": now["depassements"] if now else 0,
                "taux_precedent": respected(before) if comparable else None},
        "flux": {"crees": now["crees"] if now else 0, "resolus": now["resolus"] if now else 0,
                 "crees_precedent": before["crees"] if comparable else None,
                 "resolus_precedent": before["resolus"] if comparable else None},
        "series": [{**s, "taux": ratio(s["echeances"] - s["depassements"], s["echeances"])}
                   for s in series],
        "categories": [{**c, "taux": ratio(c["echeances"] - c["depassements"], c["echeances"])}
                       for c in by_category],
        "echeances": deadlines,
        "prioritaires": [queue.public(t) for t in actionable[:10]],
        "anomalies": unusual,
    }
