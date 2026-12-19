# Gouvernance, sécurité et RGPD

Les données sont **entièrement synthétiques**. Les mesures ci-dessous montrent comment la plateforme
traiterait des données réelles.

| Principe | Mise en œuvre | Où |
|---|---|---|
| Minimisation | Ni nom, ni e-mail, ni téléphone, ni mot de passe dans la source ; le texte libre s'arrête à Bronze (Silver ne garde que sa longueur) | `ingestion/postgres/01_source.sql`, `spark/silver.py` |
| Pseudonymisation | Identifiant client remplacé par un SHA-256 avec clé secrète (`PSEUDONYM_KEY`, hors dépôt) | `spark/silver.py` |
| Limitation de conservation | Durées par table dans le catalogue ; purge par `spark.jobs.retention` | `governance/catalog.yml` |
| Droit à l'effacement | Une suppression dans PostgreSQL est captée par Debezium puis appliquée à Silver ; Gold la suit au recalcul suivant | `spark/jobs/stream.py` |
| Exactitude | Contrôles Great Expectations et quarantaine motivée | `quality/` |
| Sécurité | Un rôle PostgreSQL par usage, Grafana et Debezium en lecture seule, ports liés à 127.0.0.1, secrets aléatoires dans `.env` | `02_databases.sh`, `docker-compose.yml` |
| Traçabilité | Source et date d'ingestion par ligne, historique Delta, journal `monitoring.job_runs` | `spark/` |
| Transparence du score | Score d'aide à la décision : aucune action automatique sur un client | `ml/predict.py` |

## Limites à énoncer honnêtement

- Une donnée pseudonymisée **reste une donnée personnelle** : changer ou perdre la clé ne l'anonymise pas
  tant que Bronze existe.
- L'effacement n'est pas propagé à Bronze, à la quarantaine, à Kafka (7 jours) ni aux anciennes versions
  Delta : en production, il faudrait un `DELETE` ciblé suivi d'un `VACUUM`.
- Pas de chiffrement TLS entre conteneurs ni de chiffrement au repos : réseau local de démonstration.
- Le catalogue est un fichier versionné complété automatiquement, pas un outil dédié comme
  DataHub ou OpenMetadata, trop lourds pour 16 Go de RAM.
