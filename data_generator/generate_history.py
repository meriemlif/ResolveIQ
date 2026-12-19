"""Génère l'historique SYNTHÉTIQUE des tickets (chemin batch), de façon reproductible.

Même graine + même --as-of + même volume = mêmes données. Aucune donnée réelle n'est utilisée.

Le dépassement du SLA n'est jamais tiré directement : il résulte d'une durée de résolution
qui dépend de facteurs en partie invisibles pour le modèle (complexité réelle, efficacité du
conseiller, aléa) et en partie observables à la création (catégorie, priorité, heure, charge).

    python generate_history.py --profile test --out /data/landing
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

CATEGORIES = ["Livraison", "Paiement", "Retour", "Compte", "Produit", "Autre"]
CATEGORY_WEIGHTS = [0.32, 0.17, 0.19, 0.12, 0.13, 0.07]
PRIORITIES = ["Basse", "Normale", "Élevée"]
# Répartition des priorités propre à chaque catégorie (Basse, Normale, Élevée).
PRIORITY_WEIGHTS = np.array([
    [0.22, 0.56, 0.22], [0.10, 0.48, 0.42], [0.30, 0.58, 0.12],
    [0.20, 0.45, 0.35], [0.38, 0.50, 0.12], [0.60, 0.35, 0.05],
])
CATEGORY_EFFORT = np.array([1.05, 1.20, 1.10, 0.70, 1.25, 0.80])
BASE_HOURS = np.array([19.0, 9.5, 3.1])  # durée médiane par priorité, avant facteurs
CHANNELS = ["web", "email", "chat", "telephone"]
CHANNEL_WEIGHTS = [0.46, 0.27, 0.18, 0.09]
CHANNEL_EFFORT = np.array([1.0, 1.18, 0.88, 0.92])
TITLES = {
    "Livraison": "Colis non reçu", "Paiement": "Problème de paiement",
    "Retour": "Demande de retour", "Compte": "Accès au compte",
    "Produit": "Question sur un produit", "Autre": "Demande générale",
}
SENTENCES = [
    "Bonjour, je vous contacte au sujet de ma demande.",
    "La situation dure depuis plusieurs jours.",
    "J'ai déjà consulté la page d'aide sans trouver de réponse.",
    "Le suivi indiqué ne correspond pas à ce que je constate.",
    "Pouvez-vous vérifier mon dossier et me donner un délai ?",
    "Plusieurs articles de la même commande sont concernés.",
    "Un premier échange n'a pas permis de régler le problème.",
    "Je peux fournir des photos et les justificatifs nécessaires.",
]
N_AGENTS = 40
HOUR = 3_600.0


def iso(seconds: np.ndarray) -> np.ndarray:
    """Horodatage UTC en texte ISO (les dates arrivent en texte brut dans Bronze)."""
    out = np.full(len(seconds), None, dtype=object)
    ok = ~np.isnan(seconds)
    stamps = (seconds[ok] * 1000).astype("int64").astype("datetime64[ms]")
    out[ok] = np.char.add(np.datetime_as_string(stamps, unit="ms"), "Z").astype(object)
    return out


def arrival_hours(rng, start: float, n_hours: int, n: int) -> tuple[np.ndarray, np.ndarray]:
    """Tickets par heure et intensité attendue : heure, jour, saison, croissance et chocs quotidiens."""
    index = pd.to_datetime(start + np.arange(n_hours) * HOUR, unit="s", utc=True)
    by_hour = np.array([.15, .10, .08, .07, .08, .15, .35, .70, 1.2, 1.6, 1.8, 1.7,
                        1.4, 1.4, 1.6, 1.6, 1.5, 1.4, 1.3, 1.3, 1.2, 1.0, .65, .35])
    by_day = np.array([1.25, 1.12, 1.05, 1.02, 1.0, .78, .68])
    by_month = np.array([1.15, .90, .92, .95, .97, 1.0, 1.10, .88, 1.02, 1.0, 1.40, 1.45])
    shocks = np.exp(rng.normal(0, .18, n_hours // 24 + 2))[np.arange(n_hours) // 24]
    growth = np.linspace(.85, 1.15, n_hours)
    weights = (by_hour[index.hour] * by_day[index.dayofweek]
               * by_month[index.month - 1] * shocks * growth)
    return rng.multinomial(n, weights / weights.sum()), weights


def queue_delay(arrivals: np.ndarray, start: float) -> np.ndarray:
    """File d'attente simulée heure par heure : renvoie l'attente, en heures de travail moyen.

    Calculée sur l'intensité attendue, pas sur les tickets tirés : l'échantillon de 1 000 tickets
    décrit ainsi la même entreprise, avec les mêmes tensions, que celui d'un million.
    """
    index = pd.to_datetime(start + np.arange(len(arrivals)) * HOUR, unit="s", utc=True)
    opened = np.where((index.hour >= 8) & (index.hour < 20), 1.75, .28)
    opened = opened * np.where(index.dayofweek >= 5, .72, 1.08)
    mean = max(arrivals.mean(), 1e-9)
    # L'effectif suit la tendance sur 4 semaines, donc avec retard sur les pics.
    trend = pd.Series(arrivals).rolling(24 * 28, min_periods=1).mean().clip(lower=mean * .5)
    capacity = opened / opened.mean() * trend.to_numpy() * 1.07
    backlog, level = np.empty(len(arrivals)), 0.0
    for i, (came, done) in enumerate(zip(arrivals, capacity)):
        level = max(0.0, level + came - done)
        backlog[i] = level
    return np.minimum(backlog / mean, 40.0)


def build(n: int, seed: int, as_of: float, days: int) -> dict[str, pd.DataFrame]:
    rng = np.random.default_rng(seed)
    n_hours = days * 24
    start = np.floor(as_of / HOUR) * HOUR - n_hours * HOUR
    arrivals, intensity = arrival_hours(rng, start, n_hours, n)
    hour_index = np.repeat(np.arange(n_hours), arrivals)
    created = np.sort(start + (hour_index + rng.random(n)) * HOUR)
    hour_index = ((created - start) // HOUR).astype(int)
    wait = queue_delay(intensity, start)[hour_index]

    cat = rng.choice(6, n, p=CATEGORY_WEIGHTS)
    draw = rng.random(n)[:, None]
    prio = (draw > PRIORITY_WEIGHTS.cumsum(axis=1)[cat][:, :2]).sum(axis=1)
    chan = rng.choice(4, n, p=CHANNEL_WEIGHTS)
    n_clients = max(50, n // 4)
    owner = rng.integers(1000, 1000 + n_clients, n)
    agent = rng.integers(1, N_AGENTS + 1, n)
    skill = np.exp(rng.normal(0, .20, N_AGENTS + 1))          # invisible pour le modèle
    complexity = np.exp(rng.normal(0, .50, n))                # invisible ; texte = indice bruité
    noise = np.exp(rng.normal(0, .42, n))

    hour = (created // HOUR).astype(int) % 24
    weekday = ((created // 86_400).astype(int) + 3) % 7
    closed_hours = (hour < 7) | (hour >= 21)
    night_wait = np.where(closed_hours & (prio < 2), rng.uniform(0, 9, n), 0)
    weekend = np.where(weekday >= 5, 1.22, 1.0)
    duration = (BASE_HOURS[prio] * CATEGORY_EFFORT[cat] * CHANNEL_EFFORT[chan] * complexity
                * skill[agent] * weekend * noise
                + wait * np.array([.55, .38, .12])[prio] + night_wait)
    duration = np.maximum(duration, .08)

    taken = created + duration * HOUR * rng.uniform(.04, .45, n)
    resolved = created + duration * HOUR
    reopened_flag = rng.random(n) < .025 + .03 * (complexity > 1.6)
    reopened = np.where(reopened_flag, resolved + rng.exponential(20, n) * HOUR, np.nan)
    resolved2 = reopened + duration * HOUR * rng.uniform(.2, .8, n)
    last_resolved = np.where(reopened_flag, resolved2, resolved)
    closed = np.where(rng.random(n) < .55, last_resolved + rng.exponential(30, n) * HOUR, np.nan)
    reprio_flag = rng.random(n) < .06
    reprio_at = np.where(reprio_flag, created + (taken - created) * rng.uniform(.2, .9, n), np.nan)
    new_prio = np.where(prio == 2, 1, prio + 1)

    # État connu à la date d'extraction : rien de postérieur à as_of n'est exporté.
    def seen(t):
        return np.where(t <= as_of, t, np.nan)

    taken_s, res_s, reo_s, res2_s, clo_s, rep_s = map(
        seen, (taken, resolved, reopened, resolved2, closed, reprio_at))
    is_reopened = ~np.isnan(reo_s)
    final_res = np.where(is_reopened, res2_s, res_s)
    status = np.select([~np.isnan(clo_s), ~np.isnan(final_res), ~np.isnan(taken_s)],
                       ["Fermé", "Résolu", "En cours"], "Ouvert").astype(object)
    final_prio = np.where(~np.isnan(rep_s), new_prio, prio)
    updated = np.nanmax(np.vstack([created, taken_s, res_s, reo_s, res2_s, clo_s, rep_s]), axis=0)

    ids = np.arange(1, n + 1)
    length = np.clip(np.round(1.2 + 1.9 * complexity * np.exp(rng.normal(0, .45, n))), 1, 14)
    bodies = [" ".join(SENTENCES[i % len(SENTENCES)] for i in range(k)) for k in range(15)]
    names = np.array(CATEGORIES, dtype=object)[cat]
    labels = np.array(PRIORITIES, dtype=object)
    tickets = pd.DataFrame({
        "id": ids,
        "title": [TITLES[c] for c in names],
        "description": [f"{TITLES[c]}. {bodies[int(k)]}" for c, k in zip(names, length)],
        "status": status,
        "category": names,
        "priority": labels[final_prio],
        "channel": np.array(CHANNELS, dtype=object)[chan],
        "owner_id": owner,
        "assigned_to_id": pd.array(np.where(np.isnan(taken_s), np.nan, agent), dtype="Int64"),
        "resolved_by_id": pd.array(np.where(np.isnan(res_s), np.nan, agent), dtype="Int64"),
        "created_at": iso(created),
        "resolved_at": iso(final_res),
        "closed_at": iso(clo_s),
        "updated_at": iso(updated),
    })

    change = labels[prio] + " → " + labels[new_prio]
    parts = []
    for when, action, actor, detail in (
        (created, "créé", owner, None), (rep_s, "priorité modifiée", agent, change),
        (taken_s, "pris en charge", agent, None), (res_s, "réponse envoyée (résolu)", agent, None),
        (reo_s, "rouvert par le client", owner, None),
        (res2_s, "réponse envoyée (résolu)", agent, None), (clo_s, "fermé", owner, None),
    ):
        ok = ~np.isnan(when)
        parts.append(pd.DataFrame({
            "ticket_id": ids[ok], "actor_id": actor[ok], "action": action,
            "detail": detail[ok] if detail is not None else None, "at": when[ok]}))
    events = pd.concat(parts, ignore_index=True).sort_values(["at", "ticket_id"], kind="stable")
    events.insert(0, "id", np.arange(1, len(events) + 1))
    events["created_at"] = iso(events.pop("at").to_numpy())

    # Satisfaction : 38 % de réponses, liée au délai relatif, à la réouverture et à l'aléa.
    ratio = duration / np.array([48, 24, 8])[prio]
    score = 4.75 - 1.15 * np.minimum(ratio, 2.5) - .7 * is_reopened + rng.normal(0, .8, n)
    rated_at = final_res + rng.exponential(12, n) * HOUR
    rated = (rng.random(n) < .38) & (rated_at <= as_of)
    feedbacks = pd.DataFrame({
        "ticket_id": ids[rated], "client_id": owner[rated], "agent_id": agent[rated],
        "rating": np.clip(np.round(score[rated]), 1, 5).astype(int),
        "created_at": iso(rated_at[rated])})
    feedbacks.insert(0, "id", np.arange(1, len(feedbacks) + 1))

    users = pd.DataFrame({
        "id": np.r_[np.arange(1, N_AGENTS + 1), np.arange(1000, 1000 + n_clients)],
        "role": ["agent"] * N_AGENTS + ["client"] * n_clients,
        "is_active": True,
        "created_at": iso(np.full(N_AGENTS + n_clients, start))})
    return {"users": users, "tickets": tickets, "ticket_events": events, "feedbacks": feedbacks}


def inject_anomalies(tables: dict[str, pd.DataFrame], seed: int) -> dict[str, int]:
    """Dégrade volontairement un échantillon et renvoie le décompte exact des défauts injectés."""
    rng = np.random.default_rng(seed + 1)
    t, f = tables["tickets"], tables["feedbacks"]
    n = len(t)
    order, cursor, counts = rng.permutation(n), 0, {}

    def pick(name: str, rate: float, only=None):
        nonlocal cursor
        size = max(1, int(n * rate))
        rows = order[cursor:cursor + size]
        cursor += size
        if only is not None:
            rows = rows[only.to_numpy()[rows]]
        counts[name] = len(rows)
        return rows

    col = t.columns.get_loc
    # Défauts bloquants : attendus en quarantaine.
    t.iloc[pick("categorie_inconnue", .003), col("category")] = "Inconnue"
    t.iloc[pick("priorite_invalide", .002), col("priority")] = "URGENT"
    rows = pick("resolution_avant_creation", .002, t["resolved_at"].notna())
    t.iloc[rows, col("resolved_at")] = "2019-01-01T00:00:00.000Z"
    rows = pick("date_creation_illisible", .001)
    t.iloc[rows, col("created_at")] = "pas-une-date"
    # Défauts réparables : normalisés ou complétés dans Silver.
    rows = pick("categorie_mal_formatee", .010)
    t.iloc[rows, col("category")] = ["  " + v.upper() for v in t.iloc[rows]["category"]]
    t.iloc[pick("canal_manquant", .030), col("channel")] = None
    t.iloc[pick("description_manquante", .010), col("description")] = None
    # Copies exactes : supprimées par la déduplication.
    dup = t.iloc[pick("doublon_exact", .005)]
    # Identifiant absent : copies sans id, pour ne pas perdre le ticket d'origine.
    orphans = t.iloc[pick("identifiant_absent", .001)].copy()
    t["id"] = t["id"].astype("Int64")
    orphans["id"] = pd.array([pd.NA] * len(orphans), dtype="Int64")
    tables["tickets"] = pd.concat([t, dup, orphans], ignore_index=True)
    if len(f):
        bad = rng.choice(len(f), max(1, int(len(f) * .004)), replace=False)
        f.iloc[bad, f.columns.get_loc("rating")] = rng.choice([0, 6, 9], len(bad))
        counts["note_hors_bornes"] = len(bad)
    return counts


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="/app/config/platform.yml")
    parser.add_argument("--profile", choices=["test", "dev", "scale"], default="test")
    parser.add_argument("--tickets", type=int, help="remplace le volume du profil")
    parser.add_argument("--seed", type=int)
    parser.add_argument("--as-of", help="date d'extraction ISO UTC (défaut : heure en cours)")
    parser.add_argument("--out", default="/data/landing")
    args = parser.parse_args()

    conf = yaml.safe_load(Path(args.config).read_text(encoding="utf-8"))["generation"]
    n = args.tickets or conf["profiles"][args.profile]
    seed = conf["seed"] if args.seed is None else args.seed
    if args.as_of:
        moment = datetime.fromisoformat(args.as_of.replace("Z", "+00:00"))
        moment = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    else:
        moment = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)

    tables = build(n, seed, moment.timestamp(), conf["history_days"])
    anomalies = inject_anomalies(tables, seed)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for name, frame in tables.items():
        frame.to_parquet(out / f"{name}.parquet", index=False, row_group_size=100_000)
    manifest = {
        "synthetic": True, "seed": seed, "as_of": moment.isoformat(), "tickets_requested": n,
        "rows": {name: len(frame) for name, frame in tables.items()},
        "injected_anomalies": anomalies,
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
