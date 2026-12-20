# Résultats expérimentaux avant / après

Données synthétiques. Toutes les valeurs viennent d'exécutions réelles (19 et 20 décembre 2026) et se
relisent dans `serving.ml_*`, `serving.prevision_*`, `serving.derive_*` et MLflow.

## 1. Protocole

- **Trois validations à origine glissante** dans les 85 % de tickets les plus anciens. Un ticket
  n'entre dans l'apprentissage que si son verdict était connu à la frontière.
- **Choix sur la validation seule** : un modèle explicable est préféré s'il est à moins de 0,005 de
  PR-AUC du meilleur. La stratégie de seuil (au moins 70 % d'alertes justes) a été fixée avant de lire
  les résultats.
- **L'ancien jeu de test n'est plus indépendant** : l'audit l'a consulté. Il est donné pour comparaison.
- **Jeu réservé** : un second historique, généré avec une autre graine et jamais utilisé pour les
  réglages. Il est indépendant des réglages, **pas du générateur**.

## 2. Risque de dépassement du SLA

| Mesure | Version 2, réservé | Version 4, réservé | Version 4, ancien test | Version 4, validation |
|---|---|---|---|---|
| Seuil | 0,25 | 0,48 | 0,48 | 0,48 |
| Accuracy | 0,646 | **0,733** | 0,725 | 0,801 |
| Précision | 0,581 | **0,696** | 0,681 | 0,703 |
| Rappel | **0,950** | 0,791 | 0,776 | 0,556 |
| F1 | 0,721 | **0,740** | 0,726 | 0,621 |
| ROC-AUC | 0,810 | **0,821** | 0,809 | 0,805 |
| PR-AUC | 0,793 | **0,805** | 0,785 | 0,626 |
| Brier (plus bas = mieux) | 0,179 | **0,174** | 0,180 | — |

Lecture :

- Le gain principal vient du **seuil** : 2 536 fausses alertes au lieu de 5 028 sur le jeu réservé.
  Le prix est réel : 1 532 dépassements non signalés au lieu de 368.
- Le pouvoir de classement progresse peu (+0,011 de ROC-AUC). Une part du délai est aléatoire dans le
  générateur, ce qui limite tout modèle.
- La précision visée (0,70) n'est pas tout à fait tenue hors validation : 0,696.
- Les 24 tickets les plus risqués de chaque jour sont de vrais dépassements à 83,2 % (82,2 % avant).

## 3. Ordre de traitement de la file

Rejeu heure par heure du jeu réservé. Part des interventions portant sur un vrai dépassement :

| Stratégie | 1 par heure | 2 par heure | 4 par heure |
|---|---|---|---|
| Ancienneté (FIFO) | 0,834 | 0,769 | 0,535 |
| Priorité métier | 0,551 | 0,500 | 0,523 |
| Échéance la plus proche | 0,883 | 0,845 | 0,799 |
| Risque initial | 0,883 | 0,860 | 0,804 |
| **Risque actualisé (retenu)** | **0,977** | **0,938** | **0,860** |
| Risque actualisé × priorité | 0,845 | 0,781 | 0,726 |

**Hypothèses** : équipe active de 8 h à 20 h UTC ; une intervention au moins une heure avant l'échéance
évite le dépassement. L'effet réel d'une intervention n'est pas observable dans ces données. Si les
tickets urgents comptent davantage, la variante pondérée par la priorité évite plus de dépassements
pondérés.

## 4. Explication des scores

Les contributions sont calculées à partir des coefficients, de l'ordonnée et de la standardisation du
pipeline déployé. Leur somme redonne le score de Spark avec un écart maximal de **8,9 × 10⁻¹⁶** sur
5 000 tickets. Une contribution est un écart en log-odds au ticket moyen ; elle n'est jamais présentée
comme un pourcentage.

Les variables lues sont désormais conservées avec chaque score. Pour les 526 scores plus anciens, elles
ont été relues dans l'historique Delta et acceptées seulement si elles redonnaient le même score : 526
sur 526.

## 5. Prévision de charge à 7 jours

Protocole revu le 20 décembre : trois validations successives de 60 jours, puis test des 60 derniers jours. La
méthode est choisie par pas de temps (heure, jour) et par horizon (J+1, J+2 à J+3, J+4 à J+7), **sur la
validation seule**. Un modèle ne remplace une moyenne simple que s'il gagne au moins 0,005.

Erreur relative (WAPE), moyenne des horizons :

| Méthode | Validation, jour | Test, jour | Réservé, jour | Validation, heure | Test, heure | Réservé, heure |
|---|---|---|---|---|---|---|
| Semaine précédente | 19,1 % | 21,1 % | 19,7 % | 41,0 % | 39,9 % | 37,0 % |
| **Moyenne de 4 semaines (retenue)** | **15,2 %** | **18,5 %** | 18,3 % | **33,2 %** | 32,1 % | 30,6 % |
| Régression de Poisson | 20,0 % | 19,2 % | **16,9 %** | 33,9 % | **31,3 %** | **28,6 %** |
| Gradient Boosting | 21,9 % | 24,8 % | 19,6 % | 35,3 % | 34,5 % | 29,6 % |

Lecture honnête :

- La moyenne de 4 semaines est retenue partout. **La régression de Poisson fait pourtant mieux** sur le jeu
  réservé, et sur le test au pas horaire.
- Ce qui la pénalise est la première validation (32,9 % par jour) : elle n'avait alors que peu d'historique
  avant un pic. Sur les deux suivantes, elle est à égalité ou devant (13,6 %).
- Le choix n'est pas changé après coup : ce serait sélectionner d'après le test. Avec plus d'historique, la même
  règle pourra retenir Poisson d'elle-même.
- L'intervalle visé à 80 % contient 82 % des jours de test, mais 74 % des jours du jeu réservé.
- Un afflux isolé se répercute sur la semaine suivante : la moyenne le prolonge. L'écran le signale.
- L'historique ne contient pas deux années complètes : la saison annuelle n'est pas apprise.

Version précédente, pour mémoire : une seule validation de 90 jours retenait la régression de Poisson (test :
29,2 % par heure, 17,0 % par jour ; intervalle contenant 73 % des jours). Les périodes diffèrent : ces chiffres ne
se comparent pas directement.

## 6. Dérive

Comparaison des 30 derniers jours complets aux tickets d'apprentissage.

- **Stables** : catégorie, priorité, canal, longueur de description (PSI ≤ 0,001).
- **En dérive** : tickets ouverts (7,8), dépassements récents (7,2), rythme de traitement (7,4),
  arrivées (5,0), solde (0,41). Les scores suivent (2,1).
- **Performances** : ROC-AUC hebdomadaire entre 0,766 et 0,804. L'erreur de calibration passe de 0,025
  fin octobre à un maximum de 0,089 début décembre.

Le profil des demandes n'a pas changé ; c'est la **charge** qui dépasse les niveaux connus. Le classement
des tickets résiste assez bien, mais les probabilités sont moins fiables qu'à l'entraînement. Un
réentraînement mérite d'être étudié ; il n'est jamais lancé automatiquement. Les seuils de PSI (0,10 et
0,25) sont des conventions, pas des tests statistiques.

## 7. Stabilité du flux Spark

| | Constat |
|---|---|
| Symptôme | Arrêts « Java heap space », 3 redémarrages en 1 h 30 |
| Mesure | Environ 25 Mo retenus par passage, même après ramasse-miettes |
| Cause | Plans et instantanés Delta gardés par Spark ; vider ses caches n'y change presque rien |
| Première correction | Processus renouvelé entre deux micro-lots au-delà de 55 % du tas Java ou 88 % du conteneur |
| **Défaut trouvé ensuite** | Sous activité soutenue, les lots s'enchaînent sans pause : la mémoire n'était **jamais** mesurée (0 renouvellement en 15 minutes avec un seuil abaissé à 25 %) |
| Correction finale | Contrôle au début de chaque micro-lot, avant toute écriture ; le lot est rejoué par le processus suivant |

Épreuve du 20 décembre, 0,5 opération par seconde, seuil abaissé à 35 % pour provoquer des cycles :

| Mesure | Résultat |
|---|---|
| Renouvellements sous charge | 2 en 19 minutes, aucun échec, aucun redémarrage sur erreur |
| Retard d'un lot ordinaire | 40 à 47 s |
| Retard du lot qui suit un renouvellement | 122 à 129 s, soit **environ 80 s de plus** |
| Reprise après 12 h 17 d'arrêt du PC | 900 événements rattrapés en 4 minutes |
| Ticket suivi de PostgreSQL au tableau de bord | 2 min 32 |
| Intégrité (`scripts/check_integrity.py`) | 27 contrôles, 0 anomalie, malgré 7 lots rejoués |

Le contrôle compare les 15 066 messages de Bronze et les 13 116 lignes de la source à Silver : aucun doublon, aucune
perte. Les 75 lignes absentes de Silver (61 tickets, 14 évaluations) sont en quarantaine avec un motif.

La fuite elle-même n'est pas corrigée : elle est contenue. Avec le réglage normal et une activité ordinaire, un
seul renouvellement a été observé en deux heures environ.
