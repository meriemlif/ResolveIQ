# Architecture

```mermaid
flowchart LR
  subgraph Sources
    F[Export historique<br/>Parquet]
    PG[(PostgreSQL<br/>source de démo)]
  end
  subgraph Batch[Chemin batch]
    BB[Spark : chargement]
  end
  subgraph Speed[Chemin temps réel]
    D[Debezium<br/>Kafka Connect] --> K[Kafka KRaft] --> SS[Spark Structured<br/>Streaming]
  end
  subgraph Lake[Lakehouse Delta Lake]
    B[(Bronze)] --> GX{{Great Expectations}} --> S[(Silver)] --> G[(Gold<br/>étoile, cube, features)]
    GX -- lignes fautives --> Q[(Quarantaine)]
  end
  F --> BB --> B
  PG --> D
  SS --> B
  G --> ML[Spark MLlib] --> G
  ML --> MF[MLflow]
  G --> SV[(PostgreSQL<br/>serving)] --> API[API FastAPI<br/>lecture seule, rôles] --> UI[ResolveIQ<br/>React]
  CO[(PostgreSQL<br/>comptes)] --> API
  SV --> ST[Streamlit<br/>secours]
  SS --> MO[(PostgreSQL<br/>monitoring)] --> GR[Grafana]
  A[Airflow] -. orchestre .-> BB & GX & S & G & ML
  A -. contrôle la santé .-> D
```

## Pourquoi Lambda

| Besoin | Réponse |
|---|---|
| Un gros historique sert aux tendances et à l'apprentissage | Chemin batch : rechargement complet en une passe, sans rejouer Kafka |
| Un ticket de priorité élevée n'a que 8 h de délai | Chemin temps réel : le ticket est vu et évalué peu après sa création |
| Kafka ne garde que 7 jours de messages | L'historique ne peut pas dépendre du journal, ce qui écarte Kappa ici |

**Le risque de Lambda est d'écrire la logique métier deux fois.** Ici, les deux chemins ne diffèrent que par
leur lecture de Bronze. Typage, contrôles, quarantaine, déduplication et fusion sont dans une seule
fonction, `spark/silver.py::to_silver`, et Gold dans un seul module, `spark/gold.py`.

## Réconciliation

Les tickets récents sont volontairement présents dans l'export **et** dans PostgreSQL, donc reçus deux fois.

1. `MERGE` Delta sur l'identifiant : une seule ligne par ticket dans Silver.
2. La version au `updated_at` le plus récent gagne, quel que soit le chemin ou l'ordre d'arrivée.
3. `gold.reconciliation` compte les tickets vus par le batch, le flux ou les deux.

| Problème | Traitement |
|---|---|
| Événement en double | Une version par identifiant dans le lot, puis `MERGE` sans effet si rien n'est plus récent |
| Événement tardif ou désordonné | Ignoré s'il est plus ancien que la version connue ; toujours conservé dans Bronze |
| Arrêt du flux | Reprise au checkpoint ; `txnAppId`/`txnVersion` évitent une double écriture dans Bronze |
| Mémoire de Spark qui se remplit | Processus renouvelé avant toute écriture d'un micro-lot ; ce lot est rejoué en entier |
| Batch et flux simultanés | Verrou PostgreSQL : un seul écrivain dans Silver et Gold |
| Suppression à la source | Propagée à Silver, puis à Gold au recalcul suivant. Pour effacer aussi Bronze : `spark.jobs.erase` |

## Choix techniques

| Choix | Raison |
|---|---|
| Spark en mode local dans un conteneur | 4 cœurs physiques et 16 Go de RAM. Le code est inchangé sur un cluster (seul `master` change), mais la démonstration ne tourne pas sur plusieurs machines |
| Une seule image pour Spark, MLflow, Streamlit et Airflow | Spark n'est stocké qu'une fois ; Airflow a son propre environnement Python |
| Streamlit plutôt que Superset | Équivalent accepté par le cahier des charges, beaucoup plus léger |
| React et FastAPI pour ResolveIQ | Interface de travail complète : adresses partageables, rôles, accessibilité. Une seule origine, donc aucun CORS à ouvrir |
| Streamlit conservé | Solution de secours, indépendante de l'API et de React |
| Tables `serving` dans PostgreSQL | Les interfaces répondent sans démarrer Spark |
| Comptes dans une base séparée | L'API lit les analyses avec un rôle sans droit d'écriture ; un second rôle n'accède qu'aux comptes |
| Un modèle réentraîné devient **candidat** | Il est comparé au modèle en service sur les mêmes tickets ; la mise en service est une décision humaine (`python -m ml.promote`) |
| Spark 3.5.3 et Delta 3.2.1 | Versions compatibles entre elles et avec Great Expectations 1.3 |

## Limites

- Un seul courtier Kafka et un seul nœud Spark : pas de tolérance aux pannes matérielles.
- Gold est recalculé entièrement à chaque passage : simple et sûr, mais le délai croît avec le volume.
- Les données et les délais SLA sont simulés ; les performances du modèle ne préjugent pas du réel.
