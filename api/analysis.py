"""Analyse des tickets (cube), risques de la file, équipes et satisfaction."""
import math
from datetime import timedelta

from api import queue
from api.overview import ratio, today
from api.store import cached, conf, rows
from decision.priority import updated_risk

ALL_MONTHS, ALL = "Tous", "Toutes"


def cube(where: str, params: dict) -> list[dict]:
    """Cellules du cube Spark. Chaque requête fixe les trois axes : un sous-total n'est jamais
    additionné à ses propres détails."""
    return rows(f"""SELECT annee_mois AS mois, category AS categorie, priority AS priorite, tickets::int,
        tickets_ouverts::int AS ouverts, tickets_evalues_sla::int AS evalues, depassements_sla::int AS depassements,
        taux_depassement_sla::float8 AS taux_depassement, duree_moyenne_h::float8 AS moyenne_h,
        duree_mediane_h::float8 AS mediane_h, duree_p90_h::float8 AS p90_h,
        taux_reouverture::float8 AS taux_reouverture, satisfaction_moyenne::float8 AS note
        FROM serving.cube_tickets WHERE {where}""", params)


def shifted(month: str, by: int) -> str:
    index = int(month[:4]) * 12 + int(month[5:]) - 1 + by
    return f"{index // 12}-{index % 12 + 1:02d}"


def analyse(month: str | None, category: str | None, priority: str | None) -> dict:
    m, c, p = month or ALL_MONTHS, category or ALL, priority or ALL
    params = {"m": m, "c": c, "p": p, "am": ALL_MONTHS, "a": ALL, "month": month, "category": category,
              "priority": priority, "before": shifted(month, -1) if month else None,
              "year": shifted(month, -12) if month else None}
    leaf = """(%(month)s::text IS NULL OR annee_mois = %(month)s)
              AND (%(category)s::text IS NULL OR category = %(category)s)
              AND (%(priority)s::text IS NULL OR priority = %(priority)s)"""

    def load():
        cells = {r["mois"]: r for r in cube(
            "category = %(c)s AND priority = %(p)s AND annee_mois IN (%(m)s, %(before)s, %(year)s)", params)}
        months = cube("category = %(c)s AND priority = %(p)s AND annee_mois <> %(am)s ORDER BY annee_mois", params)
        flow = """(%(category)s::text IS NULL OR category = %(category)s)
                  AND (%(priority)s::text IS NULL OR priority = %(priority)s)"""
        # En attente = créés moins premières réponses, cumulés depuis le premier jour de l'historique.
        waiting = rows(f"""SELECT * FROM (
            SELECT date AS jour, sum(crees)::int AS crees, sum(resolus)::int AS resolus,
                   sum(sum(crees - resolus)) OVER (ORDER BY date)::int AS en_attente
            FROM serving.kpi_flux_jour WHERE {flow} GROUP BY date) x
            WHERE jour < %(today)s AND (%(month)s::text IS NULL OR to_char(jour, 'YYYY-MM') = %(month)s)
            ORDER BY jour""", {**params, "today": today()})
        return {
            "cellule": cells.get(m), "mois_precedent": cells.get(params["before"]),
            "annee_precedente": cells.get(params["year"]), "mois": months,
            "categories": cube("annee_mois = %(m)s AND priority = %(p)s AND category <> %(a)s "
                               "ORDER BY tickets DESC", params),
            "priorites": cube("annee_mois = %(m)s AND category = %(c)s AND priority <> %(a)s", params),
            "croisement": cube("annee_mois = %(m)s AND category <> %(a)s AND priority <> %(a)s", params),
            "statuts": rows(f"""SELECT status AS statut, sum(tickets)::int AS tickets FROM serving.analyse_statuts
                                WHERE {leaf} GROUP BY 1""", params),
            "creneaux": rows(f"""SELECT jour_semaine AS jour, heure, sum(tickets)::int AS tickets,
                                        sum(evalues)::int AS evalues, sum(depassements)::int AS depassements
                                 FROM serving.analyse_horaire WHERE {leaf} GROUP BY 1, 2 ORDER BY 1, 2""", params),
            "en_attente": waiting}

    found = cached(("analyse", m, c, p), 30, load)
    return {**found, "selection": {"mois": month, "categorie": category, "priorite": priority},
            "mois_en_cours": today().strftime("%Y-%m")}


SLOTS = [(0, 2), (2, 4), (4, 8), (8, 24), (24, 48)]


def risks() -> dict:
    """Lecture d'ensemble de la file : où, et quand, des dépassements sont attendus."""
    tickets, parameters = queue.current(), queue.model()
    pending = [t for t in tickets if t["risque_actualise"] is not None]

    def cell(found: list[dict]) -> dict:
        return {"tickets": len(found), "attendus": sum(t["risque_actualise"] for t in found)}

    priorities = conf()["priorities"][::-1]
    landmark, steps = parameters["landmark"], [i / 20 for i in range(19)]

    def path(start: float, taken: bool) -> list[float]:
        n = len(steps)
        return [float(x) for x in updated_risk(landmark, [start] * n, steps, [taken] * n, ["Normale"] * n)]

    since = today() - timedelta(days=90)
    return {
        "ouverts": len(tickets), "en_cours_de_delai": cell(pending),
        "hors_delai": sum(t["niveau"] == "hors_delai" for t in tickets),
        "creneaux": [list(s) for s in SLOTS],
        "matrice": [{"priorite": p, "creneau": i, **cell(
            [t for t in pending if t["priorite"] == p and lo < t["heures_restantes"] <= hi])}
            for p in priorities for i, (lo, hi) in enumerate(SLOTS)],
        "echeancier": [{"heures": h, **cell([t for t in pending if t["heures_restantes"] <= h])}
                       for h in range(1, 49)],
        "repartition": [{"tranche": i / 10, **{
            p: sum(t["priorite"] == p and min(int(t["risque_actualise"] * 10), 9) == i for t in pending)
            for p in priorities}} for i in range(10)],
        "categories": sorted(({"categorie": c, **cell([t for t in pending if t["categorie"] == c]),
                               "non_affectes": sum(t["categorie"] == c and t["conseiller"] is None for t in pending)}
                              for c in conf()["categories"]), key=lambda x: -x["attendus"]),
        "trajectoires": {"ecoule": steps, "courbes": [
            {"initial": start, "pris": taken, "risque": path(start, taken)}
            for start in (.2, .5, .8) for taken in (False, True)]},
        "seuils": {k: landmark[k] for k in ("seuil_eleve", "seuil_surveillance")},
        "historique": cached(("risques", since), 60, lambda: rows("""
            SELECT category AS categorie, priority AS priorite, sum(echeances)::int AS echeances,
                   sum(depassements)::int AS depassements
            FROM serving.kpi_flux_jour WHERE date >= %(since)s AND date < %(today)s
            GROUP BY 1, 2""", {"since": since, "today": today()})),
    }


def teams(window: str) -> dict:
    found = cached(("equipes", window), 30, lambda: rows(
        "SELECT * FROM serving.equipes WHERE fenetre = %(f)s ORDER BY agent_id", {"f": window}))
    mix = cached("equipes_charge", 30, lambda: rows(
        "SELECT agent_id, priority AS priorite, sum(tickets)::int AS tickets FROM serving.equipes_charge GROUP BY 1, 2"))
    live: dict[int, dict] = {}
    for t in queue.current():
        if t["conseiller"] is not None:
            seen = live.setdefault(t["conseiller"], {"en_main": 0, "urgents": 0})
            seen["en_main"] += 1
            seen["urgents"] += t["niveau"] in ("hors_delai", "immediate", "eleve")
    out = []
    for r in found:
        n, expected, spread = r["evalues"], float(r["depassements_attendus"] or 0), float(r["alea"] or 0)
        z = (r["depassements"] - expected) / spread if spread else 0.0
        out.append({
            "conseiller": r["agent_id"], "tickets": r["tickets"], "evalues": n,
            "taux_respect": ratio(n - r["depassements"], n), "respect_attendu": ratio(n - expected, n),
            "marge": 3 * spread / n if n else None, "ecart_significatif": abs(z) >= 3 and n >= 30,
            "prise_en_charge_h": r["prise_en_charge_h"], "resolution_h": r["resolution_h"],
            "note": r["note"] if r["notes"] >= 20 else None, "notes": r["notes"],
            "taux_reouverture": ratio(r["rouverts"], r["resolus"]), "part_elevee": r["part_elevee"],
            "repartition": {m["priorite"]: m["tickets"] for m in mix if m["agent_id"] == r["agent_id"]},
            **live.get(r["agent_id"], {"en_main": 0, "urgents": 0})})
    return {"fenetre": window, "conseillers": out,
            "equipe": {"tickets": sum(r["tickets"] for r in found),
                       "taux_respect": ratio(sum(r["evalues"] - r["depassements"] for r in found),
                                             sum(r["evalues"] for r in found)),
                       "en_main": sum(x["en_main"] for x in live.values())}}


def opinion(found: list[dict]) -> dict:
    """Note moyenne, CSAT (4 ou 5 sur 5) et taux de réponse d'un groupe, avec sa taille."""
    asked = sum(r["tickets"] for r in found)
    marks = [(r["note"], r["tickets"]) for r in found if r["note"] is not None]
    n = sum(k for _, k in marks)
    if not n:
        return {"clients": asked, "reponses": 0, "note": None, "csat": None, "taux_reponse": ratio(0, asked),
                "marge": None}
    mean = sum(x * k for x, k in marks) / n
    spread = math.sqrt(sum(k * (x - mean) ** 2 for x, k in marks) / n)
    return {"clients": asked, "reponses": n, "note": mean, "csat": sum(k for x, k in marks if x >= 4) / n,
            "taux_reponse": n / asked, "marge": 1.96 * spread / math.sqrt(n)}


def satisfaction(category: str | None, months: int) -> dict:
    since = shifted(today().strftime("%Y-%m"), 1 - months)
    found = cached(("satisfaction", category, since), 30, lambda: rows("""
        SELECT annee_mois AS mois, category AS categorie, depasse, rouvert, delai, note, sum(tickets)::int AS tickets
        FROM serving.analyse_satisfaction WHERE annee_mois >= %(since)s
             AND (%(c)s::text IS NULL OR category = %(c)s) GROUP BY 1, 2, 3, 4, 5, 6""",
        {"since": since, "c": category}))

    def by(*keys: str) -> list[dict]:
        groups: dict[tuple, list] = {}
        for r in found:
            if all(r[k] is not None for k in keys):
                groups.setdefault(tuple(r[k] for k in keys), []).append(r)
        return [{**dict(zip(keys, k)), **opinion(v)} for k, v in sorted(groups.items())]

    return {"depuis": since, "ensemble": opinion(found),
            "notes": [{"note": i, "reponses": sum(r["tickets"] for r in found if r["note"] == i)}
                      for i in range(1, 6)],
            "mois": by("mois"), "categories": by("categorie"), "sla": by("depasse"), "delais": by("delai"),
            "reouverture": by("rouvert"), "delai_et_sla": by("delai", "depasse"),
            "reouverture_et_sla": by("rouvert", "depasse")}
