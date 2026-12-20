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
| Contrôle d'accès | Comptes propres à ResolveIQ dans une base séparée ; trois rôles au moindre privilège, vérifiés par le serveur ; les mesures par conseiller sont réservées au responsable | `api/auth.py`, `api/main.py` |
| Protection des comptes | Mots de passe hachés (scrypt, sel aléatoire), session de 8 h en cookie HttpOnly et SameSite=Strict dont seule l'empreinte est stockée, 5 essais par compte en 15 minutes | `api/auth.py` |
| Transparence du score | Score d'aide à la décision : aucune action automatique sur un client | `ml/predict.py` |

## Limites à énoncer honnêtement

- Une donnée pseudonymisée **reste une donnée personnelle** : changer ou perdre la clé ne l'anonymise pas
  tant que Bronze existe.
- L'effacement n'est pas propagé à Bronze, à la quarantaine, à Kafka (7 jours) ni aux anciennes versions
  Delta : en production, il faudrait un `DELETE` ciblé suivi d'un `VACUUM`.
- Le journal des connexions garde l'identifiant, l'adresse et l'heure, sans purge automatique : une durée de
  conservation reste à fixer. Il n'y a ni double authentification ni récupération de mot de passe.
- Pas de chiffrement TLS entre conteneurs ni de chiffrement au repos : réseau local de démonstration.
- Le catalogue est un fichier versionné complété automatiquement, pas un outil dédié comme
  DataHub ou OpenMetadata, trop lourds pour 16 Go de RAM.
