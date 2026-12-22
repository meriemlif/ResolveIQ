# Gouvernance, sécurité et RGPD

Les données sont **entièrement synthétiques**. Les mesures ci-dessous montrent comment la plateforme
traiterait des données réelles. Elles ne valent ni avis juridique ni certification.

## Principes appliqués

| Principe | Mise en œuvre | Où |
|---|---|---|
| Minimisation | Ni nom, ni e-mail, ni téléphone, ni mot de passe dans la source. Le texte libre s'arrête à Bronze : Silver n'en garde que la longueur | `ingestion/postgres/01_source.sql`, `spark/silver.py` |
| Pseudonymisation | Identifiant client remplacé par un SHA-256 avec clé secrète (`PSEUDONYM_KEY`, hors dépôt), y compris dans la quarantaine | `spark/erasure.py`, `spark/silver.py` |
| Limitation de conservation | Durée par table dans le catalogue ; purge à la demande par `spark.jobs.retention`. Journal des connexions : 180 jours, purgé à chaque essai de connexion | `governance/catalog.yml`, `api/auth.py` |
| Droit à l'effacement | `spark.jobs.erase` efface une personne de toutes les couches et empêche son retour | `spark/jobs/erase.py`, `spark/erasure.py` |
| Exactitude | Contrôles Great Expectations et quarantaine motivée | `quality/` |
| Sécurité | Un rôle PostgreSQL par usage, Grafana et Debezium en lecture seule, ports liés à 127.0.0.1, secrets aléatoires dans `.env` | `02_databases.sh`, `docker-compose.yml` |
| Traçabilité | Source et date d'ingestion par ligne, historique Delta, journal `monitoring.job_runs` | `spark/` |
| Contrôle d'accès | Comptes propres à ResolveIQ dans une base séparée ; trois rôles au moindre privilège, vérifiés par le serveur ; mesures par conseiller réservées au responsable | `api/auth.py`, `api/main.py` |
| Protection des comptes | Mots de passe hachés (scrypt, sel aléatoire), session de 8 h en cookie HttpOnly et SameSite=Strict dont seule l'empreinte est stockée, 5 essais par compte en 15 minutes | `api/auth.py` |
| Transparence du score | Score d'aide à la décision : aucune action automatique sur un client | `ml/predict.py` |

## Cycle de vie d'une donnée personnelle

| Couche | Ce qu'elle contient | Durée | À l'effacement |
|---|---|---|---|
| PostgreSQL source | Identifiant client, texte libre | Fixée par l'application | Suppression par l'application, **première étape** |
| Export historique (Parquet) | Identifiant client, texte libre | À fixer par l'émetteur du fichier | Non modifié ; ses lignes sont filtrées à chaque relecture |
| Kafka | Copie de chaque changement | 7 jours | Expire seul ; une relecture est vidée avant Bronze |
| Bronze batch | Identifiant client, texte libre | 365 jours | Lignes supprimées |
| Bronze CDC | Message complet, image avant suppression comprise | 365 jours | Clé et contenu vidés ; la position reste, donc la continuité se contrôle encore |
| Quarantaine | Pseudonyme, longueur du texte, motifs | 90 jours | Lignes supprimées |
| Silver | Pseudonyme | 1 095 jours | Lignes supprimées |
| Gold par ticket | Pseudonyme ou numéro de ticket | Recalculée depuis Silver | Lignes supprimées |
| Gold agrégée | Effectifs et moyennes | Recalculée depuis Silver | Corrigée au recalcul suivant |
| PostgreSQL `serving` | Numéros de tickets ouverts, agrégats | Remplacée à chaque publication | Lignes supprimées |
| Modèle et MLflow | Coefficients et mesures, aucune ligne de ticket | — | Non concerné ; un réentraînement ne verra plus la personne |
| `silver.effacements` | Pseudonymes du client et de ses tickets, date | 1 095 jours | Seule trace gardée, nécessaire pour refuser une relecture |

## Procédure d'effacement

1. Supprimer la personne dans l'application source et attendre que le flux soit à jour.
2. `python -m spark.jobs.erase --client <id>` : montre les lignes concernées, sans rien changer.
3. Ajouter `--apply` : inscription au registre, suppression, puis `VACUUM` immédiat des anciens fichiers.
4. Relancer `spark.jobs.gold` pour corriger les agrégats.

L'opération est irréversible et supprime l'historique Delta des tables touchées. **Elle n'a jamais été lancée
sur les données de la plateforme.** Elle est démontrée sur des données fictives dans deux conteneurs
jetables par `python scripts/demo_effacement.py`, qui relit tous les fichiers Parquet avant et après, puis
rejoue l'export. Résultat : [demo_effacement.txt](../docs/audit/demo_effacement.txt). Quatre tests couvrent
aussi le rejeu, le message de suppression tardif et le client qui revient.

## Limites

- Une donnée pseudonymisée **reste une donnée personnelle**. Qui détient la clé peut refaire le lien.
- Bronze garde l'identifiant et le texte en clair pendant 365 jours : c'est la contrepartie d'une couche
  brute fidèle. En production, il faudrait en restreindre l'accès ou chiffrer ces colonnes.
- Le journal Delta garde des bornes statistiques (plus petite et plus grande valeur d'un fichier), où un
  identifiant peut subsister jusqu'au nettoyage du journal, 30 jours par défaut.
- Kafka garde la copie des messages jusqu'à 7 jours. Les sauvegardes, les journaux de PostgreSQL et l'export
  d'origine sont hors du périmètre de `spark.jobs.erase`.
- Les rapports Great Expectations peuvent citer des exemples de valeurs fautives ; ils sont remplacés à
  chaque exécution.
- La purge par durée et l'effacement se lancent à la main. La durée de Bronze batch repart à chaque
  rechargement du même export.
- Ni registre des traitements, ni analyse d'impact, ni recueil du consentement : ces démarches relèvent de
  l'organisation, pas du code.
- Ni double authentification, ni récupération de mot de passe, ni TLS entre conteneurs, ni chiffrement au
  repos : réseau local de démonstration.
- Le catalogue est un fichier versionné complété automatiquement, pas un outil dédié comme DataHub ou
  OpenMetadata, trop lourds pour 16 Go de RAM.
