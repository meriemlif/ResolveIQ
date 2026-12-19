# SupportAI Analytics

**Pilotage intelligent du service client** : suivi en temps réel des tickets de support et prédiction du
risque de dépassement des délais de résolution (SLA).

Projet du module *Processus Décisionnel Big Data*, 5e année IADM, EMSI Casablanca.

> Toutes les données sont **synthétiques**. Les délais SLA (Élevée 8 h, Normale 24 h, Basse 48 h) sont des
> hypothèses de simulation, pas des engagements contractuels.

## Problématique

Un e-commerçant reçoit un grand volume de demandes (livraison, paiement, retour, compte, produit). Le
responsable du support doit savoir où il en est et **quels tickets risquent de dépasser leur délai**, dès leur
création. La plateforme donne à chaque ticket ouvert une probabilité de dépassement.

## Architecture

Architecture **Lambda** en médaillon Bronze, Silver, Gold sur Delta Lake. Le schéma, la justification du
choix et ses limites sont dans [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

| Volet | Technologie |
|---|---|
| Ingestion | PostgreSQL 17 → Debezium 3.1 (Kafka Connect) → Kafka 3.9 en mode KRaft |
| Traitement | Spark 3.5.3 : batch et Structured Streaming |
| Lakehouse et qualité | Delta Lake 3.2.1, Great Expectations 1.3 |
| Analytics | Spark SQL : schéma en étoile, `CUBE`, `ROLLUP` |
| Machine Learning | Spark MLlib, MLflow 2.19 |
| Orchestration | Airflow 2.10 |
| Restitution | Streamlit et Plotly (métier), Grafana 11.4 (monitoring) |

## Prérequis

- Windows avec Docker Desktop (WSL 2), ou Linux/macOS avec Docker Compose v2
- 16 Go de RAM dont 8 Go pour Docker, 15 Go de disque libre
- Aucune installation de Python, Java ou Spark n'est nécessaire sur la machine

## Installation (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\init-env.ps1
```

Crée `.env` avec des mots de passe aléatoires. Ce fichier n'est jamais versionné.

```powershell
docker compose build jobs
```

## Lancement

**1. Chaîne batch** : données, Bronze, qualité, Silver, Gold, entraînement, prédictions, catalogue.

```powershell
powershell -ExecutionPolicy Bypass -File scripts\pipeline.ps1 -Profil dev
```

| Profil | Tickets | Usage |
|---|---|---|
| `test` | 1 000 | vérification rapide |
| `dev` | 100 000 | démonstration |
| `scale` | 1 000 000 | montée en charge |

Changer de profil sur une base déjà remplie mélange deux historiques : faire d'abord une
[remise à zéro](#arrêt-redémarrage-et-remise-à-zéro).

**2. Temps réel et interfaces**

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1
```

L'option `-SansAirflow` économise environ 1 Go de RAM.

| Interface | Adresse | Compte |
|---|---|---|
| Dashboard métier | http://127.0.0.1:18501 | aucun |
| Grafana | http://127.0.0.1:13000 | `admin` / `GRAFANA_ADMIN_PASSWORD` dans `.env` |
| Airflow | http://127.0.0.1:18080 | `admin` / `AIRFLOW_ADMIN_PASSWORD` dans `.env` |
| MLflow | http://127.0.0.1:15000 | aucun |

**3. Orchestration** : dans Airflow, activer le DAG `supportai_pipeline`. L'activer lance une exécution ;
il tourne ensuite chaque nuit à 2 h (UTC).

## Scénario de démonstration

1. Ouvrir le dashboard (page *Risque SLA*, actualisation automatique) et Grafana.
2. Simuler l'activité du support :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\simulate.ps1 -Duree 180 -Debit 2
```

3. Dans un second terminal, créer un ticket et le suivre de PostgreSQL au dashboard :

```powershell
docker compose run --rm -e SPARK_DRIVER_MEMORY=800m -e SPARK_CORES=1 jobs python -m scripts.trace_ticket
```

4. Montrer le ticket et son score dans *Risque SLA*, les tickets passés à `batch+streaming` ou `streaming`
   dans *Vue d'ensemble*, puis le débit et le retard dans Grafana.

Lancer les interfaces **au moins 5 minutes avant** de présenter : les premiers micro-lots sont plus lents.

<!-- RESULTATS -->

## Tests

```powershell
docker compose run --rm jobs python -m pytest -q -p no:cacheprovider /app/tests
```

Ils couvrent la reproductibilité du générateur, la quarantaine, l'idempotence, les versions tardives, la
pseudonymisation, la suppression, les totaux du cube et l'**absence de fuite de données** dans les variables.

## Gouvernance

- Catalogue : [governance/catalog.yml](governance/catalog.yml), complété par les schémas réels avec
  `python -m spark.jobs.catalog`
- RGPD et sécurité : [governance/RGPD.md](governance/RGPD.md)
- Formules, dénominateurs et grains : [docs/INDICATEURS.md](docs/INDICATEURS.md)

Pour récupérer les rapports Great Expectations et le catalogue dans `data\reports` :

```powershell
docker compose cp mlflow:/data/reports ./data/reports
```

## Organisation

```
airflow/         DAG et démarrage             ml/            entraînement et prédiction
config/          référentiel métier           orchestration/ contrôles du DAG
dashboards/      dashboard Streamlit          quality/       règles Great Expectations
data_generator/  historique et flux simulés   scripts/       commandes PowerShell et démonstration
governance/      catalogue et RGPD            spark/         Bronze, Silver, Gold, streaming
grafana/         monitoring provisionné       tests/         tests Spark et générateur
ingestion/       source PostgreSQL, Debezium  docs/          architecture, indicateurs, contributions
```

## Arrêt, redémarrage et remise à zéro

Arrêter sans perdre de données :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\stop.ps1
```

Redémarrer : relancer `scripts\start.ps1`. Le flux reprend à son dernier checkpoint.

Remise à zéro complète, qui **efface les données de ce projet** uniquement :

```powershell
docker compose --profile stream --profile orchestration --profile ui --profile jobs down -v
```
