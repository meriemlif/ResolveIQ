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

## Mesures de ResolveIQ

| Mesure | Définition | À ne pas confondre avec |
|---|---|---|
| Risque à la création | Probabilité de dépassement produite par le modèle MLlib en service | Le niveau d'urgence |
| Risque actuel | Le même score, actualisé selon le temps écoulé et la prise en charge (second modèle) | Un résultat constaté |
| Niveau d'urgence | Règle de gestion : temps restant et risque actuel, seuils dans `serving` | Une probabilité |
| Dépassements attendus | Somme des risques actuels d'un groupe de tickets ouverts | Un nombre de dépassements observés |
| Respect attendu d'un conseiller | Taux obtenu par les tickets comparables (même semaine, priorité et catégorie) | Un objectif fixé |
| Écart significatif | Écart qui dépasse la marge due au hasard, vu le nombre de tickets | Un jugement sur la personne |
| CSAT | Part des notes 4 et 5 parmi les **réponses** | L'avis de tous les clients |
| WAPE | Somme des écarts absolus / volume réel total | Un taux de bonnes réponses |
| PSI | Écart entre deux répartitions ; 0,1 et 0,25 sont des conventions | Un test statistique |

Un total affiché dans l'analyse lit **une** cellule du cube. Les sous-totaux ne sont jamais additionnés entre
eux ; les tests de l'API le vérifient.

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
