# Conformité au cahier des charges

| Exigence | État | Preuve |
|---|---|---|
| Ingestion en flux (Kafka Connect, Debezium) | Satisfaite | Connecteur PostgreSQL RUNNING ; création, modification et suppression captées |
| Lakehouse Delta Lake | Satisfaite | 30 tables Delta cataloguées |
| Great Expectations à l'entrée de Silver | Satisfaite | `quality/rules.py`, rapports HTML, quarantaine motivée |
| Cube analytique Spark SQL | Satisfaite | `gold.cube_tickets` (`CUBE`), `gold.rollup_temps` (`ROLLUP`) |
| Modèle Spark MLlib et feature engineering | Satisfaite | Deux modèles, deux références, découpage temporel, test anti-fuite |
| DAG Airflow sur toute la chaîne | Satisfaite | 12 tâches réussies |
| Suivi MLflow | Satisfaite | Paramètres, métriques, artefacts, modèle versionné « champion » |
| Dashboard métier (Superset ou équivalent) | Satisfaite | Streamlit, 5 pages |
| Monitoring temps réel Grafana | Satisfaite | 13 panneaux provisionnés |
| Catalogue, sécurité, RGPD | Satisfaite, avec limites | Catalogue en fichier ; effacement non propagé à Bronze et Kafka |
| Architecture Lambda justifiée, réconciliation Gold | Satisfaite | `docs/ARCHITECTURE.md`, `gold.reconciliation` |
| Bronze brut, avec source et horodatage | Satisfaite | Colonnes `_source` et `_ingested_at` |
| Volume justifiant un traitement distribué | Satisfaite | 1 million de tickets, 5 millions de lignes, sur un seul nœud |
| Dépôt Git, README, docker-compose, génération | Satisfaite en local | **Publication sur GitHub à faire** |
| Rapport technique de 15 à 20 pages | **À faire** | Préparé séparément |
| Support de 10 à 15 diapositives | **À faire** | Préparé séparément |
| Démonstration en direct | Prête, **à répéter** | Scénario du README |
| Fiche de contribution individuelle | **À compléter** | Modèle dans `docs/CONTRIBUTIONS.md` |
