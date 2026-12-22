# Conformité au cahier des charges

La [matrice reconstruite à partir des deux pages du PDF officiel](audit/VALIDATION_TECHNIQUE.md)
fait référence pour les exigences, les preuves et les réserves. Le tableau ci-dessous récapitule les
fonctionnalités techniques. Les [mesures initiales](evolution/03_audit_final.md) sont historiques.

## Exigences techniques

| Exigence | État | Preuve |
|---|---|---|
| Ingestion en flux (Kafka Connect, Debezium) | Satisfaite | Connecteur PostgreSQL RUNNING ; créations, modifications et suppressions captées |
| Lakehouse Delta Lake | Satisfaite | 51 tables documentées au catalogue |
| Great Expectations à l'entrée de Silver | Satisfaite | `quality/rules.py`, rapports HTML, quarantaine motivée, écran Qualité des données |
| Cube analytique Spark SQL | Satisfaite | `gold.cube_tickets` (`CUBE`), `gold.rollup_temps` (`ROLLUP`), écran Analyse des tickets |
| Modèle Spark MLlib et variables | Satisfaite | Trois algorithmes, deux références, validation à origine glissante, jeu réservé, test anti-fuite |
| DAG Airflow sur toute la chaîne | Partielle | 14 tâches réussies en exécution manuelle. Le flux est supervisé par le DAG et lancé par Compose |
| Suivi MLflow | Satisfaite | Paramètres, métriques, artefacts, versions, alias « champion » et « candidat » |
| Dashboard métier (Superset ou équivalent) | Satisfaite | ResolveIQ (React), et Streamlit en secours |
| Monitoring temps réel Grafana | Satisfaite | 13 panneaux, requêtes vérifiées par `scripts/check_grafana.py` |
| Catalogue, sécurité, RGPD | Satisfaite, avec limites | Catalogue consultable dans l'interface ; effacement non propagé à Bronze ni à Kafka |
| Architecture Lambda justifiée, réconciliation | Satisfaite | `ARCHITECTURE.md`, `gold.reconciliation`, `scripts/check_integrity.py` |
| Bronze brut, avec source et horodatage | Partielle | Colonnes `_source` et `_ingested_at`. Enveloppes de suppression conservées, tombstones nuls filtrés |
| Volume justifiant un traitement distribué | Partielle | Mesure historique à un million de tickets, Spark local, nécessité de distribution à justifier |
| Dépôt Git, README, docker-compose, génération | Satisfaite en local | Le PDF demande un dépôt Git sans imposer GitHub |

## Aide à la décision

| Fonction | État | Où | Réserve |
|---|---|---|---|
| Fiche ticket et historique | Satisfaite | Clic sur un ticket | Tickets ouverts seulement |
| Explication locale du score | Satisfaite | Fiche ticket | Exacte pour le modèle ; elle ne prouve pas une cause |
| Analyse multidimensionnelle | Satisfaite | Analyse des tickets | — |
| Risques SLA | Satisfaite | Risques SLA | Les dépassements attendus sont une estimation |
| Simulateur | Satisfaite | Simulateur | Les coûts sont fictifs, à fixer avec le métier |
| Performance des équipes | Satisfaite | Équipes | Conseillers simulés |
| Satisfaction client | Satisfaite | Satisfaction | 38 % de réponses ; associations, pas causes |
| Performance du modèle | Satisfaite | Modèles | Le jeu réservé partage le générateur |
| Prévision à 7 jours | Satisfaite | Prévision de charge | Saison annuelle non apprise |
| Dérive | Satisfaite | Modèles, Dérive | Elle informe ; elle ne relance rien |
| Qualité et gouvernance | Satisfaite | Qualité des données | — |
| Supervision | Satisfaite | Supervision | Sondes fonctionnelles, sans envoi d'alerte |
| Comptes et rôles | Satisfaite | Comptes | Ni double authentification, ni TLS |

## Livrables restants

| Livrable | État |
|---|---|
| Rapport technique de 15 à 20 pages | **À compléter** par l'équipe avec les nouveaux résultats ; le document Word n'a pas été modifié |
| Support de 10 à 15 diapositives | **À faire** |
| Démonstration en direct | Prête, **à répéter** : [SCENARIO_JURY.md](SCENARIO_JURY.md) |
| Fiche de contribution individuelle | **À compléter** : [CONTRIBUTIONS.md](CONTRIBUTIONS.md) |
