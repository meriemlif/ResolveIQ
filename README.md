# ResolveIQ (SupportAI Analytics)

**Plateforme décisionnelle de pilotage du support client** : suivi en temps réel des tickets, prédiction
expliquée du risque de dépassement des délais (SLA) et simulation des règles d'alerte.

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
| Restitution | **ResolveIQ** : React 19, TypeScript, ECharts, API FastAPI. Streamlit en secours, Grafana 11.4 pour le monitoring |

## Prérequis

- Windows avec Docker Desktop (WSL 2), ou Linux/macOS avec Docker Compose v2
- 16 Go de RAM dont 8 Go pour Docker, 15 Go de disque libre
- Aucune installation de Python, Java ou Spark n'est nécessaire pour lancer la plateforme
- Node.js et npm, seulement pour les tests de l'interface (`npm ci` dans `frontend/`, une fois)

## Installation (PowerShell)

```powershell
powershell -ExecutionPolicy Bypass -File scripts\init-env.ps1
```

Crée `.env` avec des mots de passe aléatoires. Ce fichier n'est jamais versionné.

```powershell
docker compose --profile ui build jobs resolveiq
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

L'option `-SansAirflow` économise environ 1 Go de RAM ; `-Consultation` ouvre ResolveIQ seul, sur les
dernières données publiées.

> **Pour une démonstration, utiliser `-SansAirflow` et démarrer au moins 30 minutes avant.** Si le DAG est activé et
> qu'un créneau est en retard, Airflow lance dès son démarrage une exécution complète d'environ 25 minutes. Après un
> long arrêt, le flux met quelques minutes à rattraper son retard : l'accueil n'est pas à jour avant.

| Interface | Adresse | Compte |
|---|---|---|
| **ResolveIQ** | http://127.0.0.1:18600 | `responsable`, `analyste` ou `admin` ; mots de passe `RESOLVEIQ_…_PASSWORD` dans `.env` |
| Streamlit (secours) | http://127.0.0.1:18501 | aucun |
| Grafana | http://127.0.0.1:13000 | `admin` / `GRAFANA_ADMIN_PASSWORD` dans `.env` |
| Airflow | http://127.0.0.1:18080 | `admin` / `AIRFLOW_ADMIN_PASSWORD` dans `.env` |
| MLflow | http://127.0.0.1:15000 | aucun |

**3. Orchestration** : dans Airflow, activer le DAG `supportai_pipeline`. L'activer lance une exécution ;
il tourne ensuite chaque nuit à 2 h (UTC). Le partage des rôles entre Compose, le flux et Airflow est expliqué
dans [docs/ORCHESTRATION.md](docs/ORCHESTRATION.md).

## Écrans de ResolveIQ

| Écran | Question à laquelle il répond | Responsable | Analyste | Admin |
|---|---|---|---|---|
| Vue d'ensemble, Centre d'alertes, fiche ticket | Que traiter maintenant, et pourquoi ? | oui | oui | oui |
| Prévision de charge | Combien de tickets dans les 7 jours ? | oui | oui | oui |
| Analyse des tickets | Où et quand les délais sont-ils dépassés ? | oui | oui | non |
| Risques SLA | Où agir en premier ? | oui | oui | non |
| Simulateur | À partir de quel risque alerter ? | oui | oui | non |
| Équipes | Qui s'écarte de ce qu'on attend de ses dossiers ? | oui | non | non |
| Satisfaction | Que disent les clients, selon le délai ? | oui | oui | non |
| Modèles et dérive | Peut-on se fier au modèle ? | oui | oui | oui |
| Qualité des données | Que valent les données ? | oui | oui | oui |
| Supervision | La chaîne fonctionne-t-elle vraiment ? | non | oui | oui |
| Comptes | Qui a accès à quoi ? | non | non | oui |

Les droits sont vérifiés par le serveur à chaque demande. ResolveIQ ne modifie jamais les données d'analyse,
le modèle ni les tickets.

## Démonstration

Le déroulé complet, les phrases à dire et les solutions de secours sont dans
[docs/SCENARIO_JURY.md](docs/SCENARIO_JURY.md).

## Résultats obtenus

Mesures faites du 19 au 25/12/2026, datées ci-dessous, sur un portable Intel i5-8365U (4 cœurs), 16 Go de RAM, 7,7 Go pour Docker.

### Modèle en service (version 4, régression logistique enrichie, seuil 0,48)

Mesuré le 19/12 sur un **historique réservé** : 15 224 tickets générés à part et jamais utilisés pour les réglages.

| Mesure | Version 2 (seuil 0,25) | Version 4 (seuil 0,48) |
|---|---|---|
| Précision des alertes | 58,1 % | **69,6 %** |
| Dépassements détectés (rappel) | **95,0 %** | 79,1 % |
| F1 | 0,721 | **0,740** |
| ROC-AUC | 0,810 | **0,821** |
| PR-AUC | 0,793 | **0,805** |
| Fausses alertes | 5 028 | **2 536** |
| Dépassements non signalés | **368** | 1 532 |

**Lecture.** Avec un coût hypothétique de trois points par oubli et un par fausse alerte, les deux
politiques historiques coûtent respectivement 6 132 et 7 132 points. À seuil identique, la v4 coûte
un peu moins sur cet historique déjà consulté. Le simulateur choisit ses scénarios sur validation.
Voir la [comparaison des 101 seuils et des capacités](docs/audit/VALIDATION_TECHNIQUE.md). Les comparaisons
complètes (Random Forest, Gradient Boosting, références, prévision de charge, dérive) sont dans
[docs/evolution/02_resultats_experimentaux.md](docs/evolution/02_resultats_experimentaux.md).

**Sur les tickets récents**, la version 4 baisse : ROC-AUC 0,772 et précision 65,4 % (15 119 tickets, mesure du 22/12).
La charge dépasse les niveaux connus à l'entraînement.

**Ordre de traitement**, rejeu simulé à deux interventions par heure ouvrée. Part des interventions visant un ticket
qui aurait dépassé son délai :

| Ordre | Validation | Jeu réservé |
|---|---|---|
| Ordre d'arrivée | 50,2 % | 76,9 % |
| Échéance la plus proche | 73,9 % | 84,5 % |
| **Risque actualisé** | **79,3 %** | **93,8 %** |

Les paramètres ont été choisis sur la période de développement : l'écart de validation est optimiste.

### Volumes et durées

Chargements complets du 19/12, avec les doublons et anomalies ajoutés par le générateur.

| Mesure | 100 000 tickets | 1 000 000 de tickets |
|---|---|---|
| Lignes Bronze (tickets, événements, évaluations) | 504 634 | 5 047 642 |
| Lignes en quarantaine | 1 051 | 10 508 |
| Copies exactes de tickets supprimées | 500 | 5 000 |
| Chaîne batch complète, génération et ML compris | 8,4 min | 12,8 min |
| ROC-AUC de la régression logistique | 0,800 | 0,808 |

Les deux durées ne se comparent pas directement : celle de 100 000 tickets inclut aussi le démarrage des
services, le chargement de la source et le catalogue.

Le banc d'essai du 22/12 annonce 5 034 076 lignes pour un million de tickets : il utilise un jeu **sans** anomalies, d'où
l'écart avec 5 047 642. De même, la quarantaine compte 1 164 lignes depuis le 22/12, flux compris, contre 1 051 pour
le seul historique.

**PostgreSQL ou Spark ?** Jusqu'à 100 000 tickets, PostgreSQL est plus rapide partout. À un million, Spark démarré gagne sur
la jointure, le cube et la fenêtre (× 1,4 à × 2,9). Sur ces requêtes, PostgreSQL n'a utilisé qu'un processus ; limité
à un cœur, Spark ne garde l'avantage que sur le cube. Mesures, méthode et limites :
[docs/audit/BENCHMARK.md](docs/audit/BENCHMARK.md).

- DAG Airflow complet, exécution planifiée du 22/12, flux en pause : 14 tâches sur 14 réussies, en 25 minutes, dont 9
  d'entraînement.
- Du ticket créé dans PostgreSQL à son score dans le dashboard : **2 à 3 minutes** (de 130 à 161 s
  jusqu'à PostgreSQL selon les essais du 19 au 25/12 ; 180 s jusqu'à l'écran le 25/12).
- Réconciliation : 322 tickets valides créés par le flux dans la source, 322 dans Gold ; les 1 981 tickets
  reçus par les deux chemins sont comptés une seule fois.

## Limites

- Données simulées : les performances du modèle ne préjugent pas de données réelles.
- Un seul nœud Spark (mode local) et un seul courtier Kafka : le code est prêt pour un cluster, mais la
  démonstration n'est pas répartie sur plusieurs machines.
- Latence de quelques minutes, car les faits sont recalculés en entier à chaque passage. C'est suffisant
  pour un SLA de 8 h, pas pour une alerte à la seconde.
- Toute la plateforme occupe presque toute la mémoire d'un PC de 16 Go : fermer les autres applications.
- L'effacement d'une personne couvre toutes les couches du lakehouse, mais se lance à la main et laisse Kafka expirer en
  7 jours (voir `governance/RGPD.md`).

## Tests

```powershell
powershell -ExecutionPolicy Bypass -File scripts\test.ps1
```

Le script enchaîne les tests de la chaîne Spark et du Machine Learning, de l'API (plateforme démarrée) et de
l'interface. Sur 16 Go de RAM, arrêter d'abord le flux et Airflow. Après un long arrêt, attendre que le flux ait rattrapé
son retard : sinon, trois tests de l'API échouent car des jours manquent dans les données publiées.

Pour vérifier que rien n'a été perdu, dupliqué ni altéré, de l'export et de Kafka jusqu'à Silver :

```powershell
docker compose run --rm -e SPARK_DRIVER_MEMORY=900m -e SPARK_CORES=2 jobs python -m scripts.check_integrity
```

Les tests couvrent la reproductibilité du générateur, la fidélité de Bronze, l'effacement, la quarantaine, l'idempotence, les versions tardives, la
pseudonymisation, la suppression, les totaux du cube et l'**absence de fuite de données** dans les variables.

## Outils d'assistance

Le développement et la rédaction ont été réalisés avec l'assistance d'outils d'intelligence artificielle. Les résultats
présentés proviennent d'exécutions réelles, sur des données synthétiques.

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
api/             API et comptes de ResolveIQ  decision/      explication, urgence, simulation
frontend/        interface React de ResolveIQ
data_generator/  historique et flux simulés   scripts/       commandes PowerShell et démonstration
governance/      catalogue et RGPD            spark/         Bronze, Silver, Gold, streaming
grafana/         monitoring provisionné       tests/         tests Spark et générateur
benchmarks/      comparaison PostgreSQL / Spark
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
