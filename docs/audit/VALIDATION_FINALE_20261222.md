# Validation finale du 22 décembre 2026

Suite de la [validation du 20 décembre](VALIDATION_TECHNIQUE.md), qui reste inchangée. Même grille de 18 critères,
même règle : un critère n'est vert que s'il a été exécuté et vérifié.

## Les quatre réserves

### T04 · Bronze brut, tel que reçu

**Constat vérifié dans les données.** Les 18 491 messages produits par Debezium étaient tous dans Bronze, sans trou.
La remarque sur les messages vides (« tombstones ») était juste pour le code, mais aucun n'avait été perdu : le
connecteur est réglé pour ne pas en émettre. Le contrôle d'intégrité tolérait en revanche un message manquant par
suppression, ce qui aurait pu cacher une vraie perte.

| Point | Avant | Après |
|---|---|---|
| Message Kafka vide | Écarté | Conservé ; il ne produit rien dans Silver |
| En-têtes, type d'horodatage | Non conservés | Conservés |
| Colonne inconnue dans un export | Perdue sans avertissement | Conservée et signalée |
| Types d'origine de l'export | Perdus, tout devenait texte | Texte, plus le schéma d'origine : le fichier se reconstruit à l'identique |
| Contrôle d'intégrité | Continuité des positions, avec tolérance | Continuité stricte, contenu comparé à Kafka, export reconstruit et comparé dans les deux sens |

Contrôle final après 30 minutes de flux : 21 830 messages et 504 634 lignes d'export comparés, aucune différence.

Le fichier `users.parquet` de l'export n'est pas chargé : aucune analyse ne l'utilise (minimisation).

### T10 · Airflow

Exécution `scheduled__2026-12-21T02:00:00+00:00`, créée par le planificateur et non à la main :

- **14 tâches réussies sur 14, chacune au premier essai, en 24 min 47 s** (17:28 à 17:52 UTC).
- Le modèle en service est resté la version 4, fichier identique avant et après. L'entraînement a produit un
  candidat, la version 7, jugé équivalent et non mis en service.
- Conditions : flux et activité en pause pour ménager la mémoire, connecteur Debezium en marche et contrôlé par le DAG.
- L'exécution était prévue à 02:00 le 22 décembre. Airflow étant arrêté, il l'a lancée à son démarrage. Pour qu'elle
  parte à l'heure, le PC et Airflow doivent être allumés.

Le critère est retenu comme satisfait. Un jury strict peut discuter la frontière : le flux permanent est contrôlé par le
DAG, pas lancé par lui.

Le partage des rôles entre Docker Compose, le flux et Airflow est expliqué dans [ORCHESTRATION.md](../ORCHESTRATION.md).

### T16 · Gouvernance et RGPD

| Point | Avant | Après |
|---|---|---|
| Effacement | Silver, puis Gold au recalcul | Bronze, quarantaine, Silver, Gold, tables servies et anciens fichiers Delta |
| Relecture de l'export ou de Kafka | La personne serait revenue | Refusée grâce à un registre de pseudonymes |
| Quarantaine | Identifiant client et texte libre en clair | Pseudonyme et longueur du texte |
| Conservation | Bronze et quarantaine | Silver aussi, et suppression des anciens fichiers |
| Journal des connexions | Sans limite | 180 jours |

Démonstration sur 1 000 tickets fictifs dans deux conteneurs jetables : 180 lignes effacées, plus aucune trace de
l'identifiant dans les fichiers Parquet, et les 54 lignes de la personne refusées au rejeu de l'export
([sortie complète](demo_effacement.txt)). **Aucun effacement ni purge n'a été lancé sur les données de la plateforme.**
Les limites restantes sont dans [RGPD.md](../../governance/RGPD.md). Ce n'est pas une certification.

### T17 · Volume justifiant un traitement distribué

La trace de l'essai à un million de tickets a été retrouvée, et une comparaison PostgreSQL / Spark a été faite à 10 000,
100 000 et 1 000 000 de tickets, résultats identiques à l'appui ([BENCHMARK.md](BENCHMARK.md)).

- Jusqu'à 100 000 tickets, PostgreSQL est plus rapide sur les six opérations.
- À un million, Spark démarré est plus rapide sur la jointure, le cube et la fenêtre (× 1,4 à × 2,9).
- À froid, PostgreSQL reste devant partout.

**Le critère reste partiel.** Le parallélisme est utile à un million de tickets, mais ce volume tient sur une machine :
la nécessité d'une répartition sur plusieurs machines n'est pas démontrée. Le présenter ainsi au jury est plus solide que
de prétendre le contraire.

## Matrice des critères techniques

| Réf. | Attendu | 20 déc. | 22 déc. | Preuve du 22 décembre |
|---|---|:-:|:-:|---|
| T01 | Plateforme de bout en bout | ✅ | ✅ | Ticket 1000009428 suivi de PostgreSQL à sa fiche |
| T02 | Ingestion en flux, CDC | ✅ | ✅ | Connecteur RUNNING, 3 sujets, écart nul |
| T03 | Lakehouse à trois couches | ✅ | ✅ | Bronze, Silver et Gold réécrites par le DAG |
| T04 | Bronze brut, sans perte | 🟡 | ✅ | 21 830 messages et 504 634 lignes comparés, aucune différence |
| T05 | Silver contrôlé par Great Expectations | ✅ | ✅ | 26 contrôles, 1 164 lignes en quarantaine motivée |
| T06 | Gold pour SQL, ML et dashboard | ✅ | ✅ | Tâches Gold et cube réussies |
| T07 | Cube analytique | ✅ | ✅ | `CUBE` Spark SQL, tests de totaux |
| T08 | Lambda justifiée, réconciliation | ✅ | ✅ | Sources batch, flux et mixtes comptées une fois |
| T09 | Modèle Spark MLlib | ✅ | ✅ | V4 inchangée, candidat comparé |
| T10 | Orchestration Airflow | 🟡 | ✅ | Exécution planifiée 14/14 |
| T11 | Suivi MLflow | ✅ | ✅ | Version 4 en service, version 7 candidate |
| T12 | Dashboard métier | ✅ | ✅ | Trois rôles, 12 adresses chacun, 16 gestes réels |
| T13 | Monitoring Grafana | ✅ | ✅ | 13 panneaux sur 13 |
| T14 | Catalogue | ✅ | ✅ | 53 tables, régénéré, toutes documentées |
| T15 | Sécurité | ✅ | ✅ | 37 tests d'API, aucun secret dans le dépôt |
| T16 | RGPD | 🟡 | ✅ | Effacement complet démontré sur données fictives |
| T17 | Volume justifiant la distribution | 🟡 | 🟡 | Mesuré jusqu'à un million ; nécessité non démontrée |
| T18 | Faisable en local | ✅ | ✅ | Tout tourne sur le portable, traitements lourds séparés |

**17 sur 18, soit 94,4 %**, contre 14 sur 18 (77,8 %). C'est un indicateur interne, pas une note. Il ne compte ni le
rapport, ni les diapositives, ni la fiche de contribution, qui restent à faire.

## Tests

| Suite | 20 déc. | 22 déc. |
|---|---:|---:|
| Python : Spark, qualité, ML, flux, Bronze, effacement | 48 | 58 |
| API | 36 | 37 |
| Interface | 12 | 12 |
| **Total, sans échec** | **96** | **107** |

S'y ajoutent, hors total : TypeScript et compilation de production sans erreur, 30 contrôles d'intégrité sur les données
réelles, 13 requêtes Grafana et la démonstration d'effacement.

## Temps réel

Reprise après 26 heures d'arrêt : 3 229 changements rattrapés en un lot. Ticket témoin : 60,6 s jusqu'à Bronze, 68,5 s
jusqu'à Silver, 99,7 s jusqu'à Gold, 119,8 s jusqu'à la prédiction, **129,8 s jusqu'à PostgreSQL**. C'est une mesure, pas une
moyenne ; les précédentes allaient de 123 à 156 s.

[Relevé de 29 minutes](stabilite_20261222.csv), 18:03 à 18:32 UTC, avec navigation et contrôles en parallèle : API disponible aux
26 relevés, 16 lots, 3 327 événements, 0 rejet, 0 traitement en échec, 0 redémarrage du conteneur. Deux renouvellements
prévus de Spark, sans perte. Retard médian de Silver à la fin : 31,7 s. Mémoire du conteneur : jusqu'à 2 187 Mo sur 2 304.

## Limites qui restent

- Un seul nœud Spark et un seul courtier Kafka : ni répartition, ni tolérance à une panne matérielle.
- Deux à trois minutes entre un ticket et son score ; davantage pendant un renouvellement de Spark.
- Mémoire tendue : Airflow et le flux ne doivent pas travailler lourdement ensemble sur ce poste.
- Données et délais synthétiques, dérive visible sur les scores : la probabilité affichée est moins fiable que le classement.
- Effacement et purge lancés à la main ; bornes statistiques du journal Delta gardées 30 jours.
- Ni TLS interne, ni chiffrement au repos, ni double authentification.
