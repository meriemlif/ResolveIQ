# Audit du système décisionnel

Audit du 19 décembre 2026, sur la version `v1.0-streamlit`. Les chiffres viennent des tables Gold,
de `serving`, de MLflow et d'analyses rejouées sur les 99 687 tickets présents ce jour-là.

## Conclusion

La chaîne de données est fiable, mais elle n'aide pas encore à décider.

1. **Trop d'alertes.** 567 tickets ouverts sur 598 dépassent le seuil (95 %). Une liste qui contient
   presque tout n'établit aucune priorité.
2. **Le modèle n'est pas le principal responsable.** Avec les variables observables, le meilleur ROC-AUC
   possible est d'environ 0,817. Le modèle atteint déjà 0,800 : le reste est de l'aléa.
3. **Le score est figé à la création.** Il ignore le temps écoulé et la prise en charge, qui sont les
   deux informations les plus utiles pour intervenir.

Les gains se trouvent donc dans le seuil, dans l'actualisation du risque et dans l'ordre de traitement.

## Vérification des résultats annoncés

Les mesures publiées correspondent aux artefacts : 14 916 tickets de test, accuracy 0,639, précision 0,569,
rappel 0,936, F1 0,708, ROC-AUC 0,800, PR-AUC 0,775, seuil 0,25 (exécution MLflow `a634779e…`).

| Constat signalé | Explication | Nature |
|---|---|---|
| 598 ouverts, 511 à risque, 57 hors délai | Chiffres exacts. Les 511 comprennent 6 tickets **rouverts**, dont le SLA est déjà jugé respecté | Définition à corriger |
| 43 % de fausses alertes | Conséquence directe du seuil 0,25, choisi pour maximiser le F1 sur une période calme | Réglage |
| Score non recalculé | Voulu : il conserve ce qui a été prédit. Il manque un second indicateur, dynamique | Lacune |
| Scores très élevés en direct (0,62 en moyenne) | Une rafale de démonstration a porté l'arrivée à environ 620 tickets en 24 h, contre 198 en moyenne | Artefact de démonstration |

## Données synthétiques

- **Représentativité.** Heure, jour, saison, file d'attente, catégorie, priorité et canal influencent la
  durée. La complexité et l'efficacité du conseiller restent invisibles pour le modèle, ce qui est réaliste.
- **Saisonnalité forte.** Le taux de dépassement passe de 13 à 20 % la plupart des mois à environ 50 % en
  novembre et décembre, les deux années.
- **Cible.** Le dépassement n'est pas tiré au sort : il résulte de la durée simulée. Il est évalué sur la
  priorité initiale et la première résolution.
- **Déséquilibre.** 24 % de dépassements en entraînement, 21 % en validation, 47 % en test.
- **Flux et historique ne décrivaient pas la même entreprise.** Dans l'historique, la résolution médiane
  est de 16,5 h. Le simulateur de démonstration résout ses tickets en 25 minutes, sans lien avec la charge.
- **Limite.** La prise en charge intervient toujours avant 45 % de la durée totale. Un ticket non pris en
  charge à mi-délai dépasse donc presque toujours ; l'effet serait moins net sur de vraies données.

## Modèle

- **Fuite de données : aucune trouvée.** La charge et les taux récents s'arrêtent au début de l'heure de
  création. Un test retire tout le futur et vérifie que les variables passées ne changent pas.
- **Protocole fragile.** Une seule période de validation, calme, servait à choisir le seuil appliqué ensuite
  au pic de fin d'année.
- **Test déjà consulté.** Il a servi à l'audit précédent et à celui-ci. Il n'est plus présenté comme
  indépendant ; un historique réservé le remplace (`ml/holdout.py`).

### Marge de progression réelle

Le générateur étant connu, on peut calculer la probabilité exacte de dépassement à partir des seules
variables observables. C'est un plafond approché (la longueur du texte y est traitée comme un indice
gaussien). Analyse exploratoire sur trois validations temporelles :

| Période de validation | Taux réel | Modèle d'origine | Avec croisements | Plafond |
|---|---|---|---|---|
| Nov.-déc. 2025 (pic) | 48,9 % | 0,789 | 0,803 | 0,822 |
| Févr.-avr. 2026 | 15,6 % | 0,795 | 0,802 | 0,809 |
| Juin-sept. 2026 | 19,1 % | 0,815 | 0,818 | 0,821 |

*(ROC-AUC)* Un modèle nettement supérieur à 0,82 serait suspect : il faudrait y chercher une fuite.

## Indicateurs

- **Taux de respect du SLA biaisé sur les jours récents.** Il était rattaché au jour de création ; or les
  tickets récents encore ouverts n'ont pas de verdict. Il faut le rattacher au jour d'**échéance**, où tous
  les verdicts sont connus.
- **Temps restant figé** au dernier calcul Spark, donc faux dès que le flux s'arrête.
- **Fraîcheur ambiguë.** Rien ne distinguait un flux actif sans événement d'un flux arrêté.
- **Aucune action proposée** et aucun ordre de traitement justifié.

## Architecture locale

Un seul nœud Spark et un seul courtier Kafka, sans tolérance aux pannes. Il faut environ 2 min 30 entre la
création d'un ticket et son score. Toute la plateforme occupe presque toute la mémoire disponible.

## Décisions prises

| Problème | Correction | Où |
|---|---|---|
| Seuil trop bas | Cinq stratégies comparées ; seuil retenu pour au moins 70 % de vraies alertes en validation | `ml/evaluation.py` |
| Validation unique | Trois validations temporelles successives, dont un pic | `ml/train.py` |
| Effet de la charge identique pour 8 h et 48 h | Variables de charge croisées avec la priorité | `ml/features.py` |
| Score figé | Second modèle MLlib : risque sachant que le ticket est encore ouvert | `ml/landmark.py` |
| Pas d'ordre de traitement | Niveaux explicites, classement évalué contre quatre références | `decision/` |
| Tickets rouverts signalés à tort | Niveau « À surveiller », jamais « à risque » | `decision/priority.py` |
| SLA biaisé | Table des flux quotidiens, par jour d'échéance | `spark/gold.py` |
| Flux irréaliste | Activité de fond suivant les lois de l'historique | `data_generator/live_activity.py` |
| Fraîcheur ambiguë | Témoin de vie du flux | `spark/jobs/stream.py` |

Le générateur d'historique n'a **pas** été modifié.
