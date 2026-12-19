# Indicateurs, dénominateurs et grains

Les formules sont dans `MEASURES` (`spark/gold.py`), partagées par tous les agrégats.

| Indicateur | Formule | Dénominateur |
|---|---|---|
| Tickets | nombre de lignes de `fact_tickets` | — |
| Tickets ouverts (backlog) | statut Ouvert ou En cours | — |
| Tickets résolus | statut Résolu ou Fermé | — |
| Dépassements SLA | première résolution après l'échéance, ou échéance passée sans résolution | — |
| Taux de dépassement | dépassements / tickets évalués | tickets au **verdict connu** |
| Taux de respect | 1 − taux de dépassement | idem |
| Durée moyenne et médiane | heures entre création et première résolution | tickets résolus au moins une fois |
| Satisfaction | moyenne des notes de 1 à 5 | tickets **notés** uniquement |
| Taux de réouverture | tickets rouverts au moins une fois / tickets résolus au moins une fois | tickets résolus au moins une fois |
| Tickets à risque | score ≥ seuil du modèle, parmi les tickets ouverts | — |

La médiane utilise `percentile_approx` (approximation de Spark). Pour regrouper des lignes, il faut
additionner numérateurs et dénominateurs, jamais faire la moyenne de taux.

## Règles métier de simulation

- Délais SLA : Élevée 8 h, Normale 24 h, Basse 48 h, en heures calendaires. Ce sont des **hypothèses**.
- Le SLA s'évalue sur la priorité **initiale** et sur la **première** résolution.
- Un ticket ouvert encore dans les délais n'a pas de verdict : il n'entre dans aucun taux.

## Variable cible et tickets d'apprentissage

Seuls les tickets dont l'échéance est passée servent à l'apprentissage. Garder les tickets récents déjà
résolus favoriserait les résolutions rapides (censure à droite). Un ticket ouvert hors délai vaut 1.

| Table | Grain |
|---|---|
| `fact_tickets` | un ticket |
| `fact_ticket_events` | un événement de ticket |
| `fact_predictions` | un ticket × une version de modèle |
| `cube_tickets` | mois × catégorie × priorité, avec tous les sous-totaux (`CUBE`) |
| `rollup_temps` | année > mois > jour (`ROLLUP`) |
