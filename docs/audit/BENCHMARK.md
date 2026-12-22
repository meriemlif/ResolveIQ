# PostgreSQL ou Spark : que justifie notre volume ?

Mesures du 22 décembre 2026. Données : [requêtes](benchmark_requetes.csv) et [volumes](benchmark_volumes.csv).
Pour les refaire : `python benchmarks/run.py`, environ 30 minutes.

## Réponse courte

- **Jusqu'à 100 000 tickets, PostgreSQL suffit et il est plus rapide sur toutes les opérations mesurées.**
- **À un million de tickets, soit 5 millions de lignes, Spark passe devant sur les trois traitements lourds** (jointure,
  cube, fenêtre), une fois démarré. PostgreSQL garde l'avantage sur les opérations simples et à froid.
- Ces volumes tiennent sur une seule machine. **Ils ne prouvent pas qu'un cluster est nécessaire.**
- L'architecture du projet suit ce constat : Spark calcule, PostgreSQL sert les écrans.

## Méthode

| Point | Choix |
|---|---|
| Machine | Portable Intel i5-8365U, 4 cœurs, 16 Go de RAM, Docker limité à 7,7 Go |
| Moteurs | PostgreSQL 17 et Spark 3.5.3 avec Delta Lake 3.2.1, chacun dans un conteneur jetable de 4 processeurs et 4 Go |
| Réglages PostgreSQL | `shared_buffers` 1 Go, `work_mem` 64 Mo, clé primaire, index sur le ticket des événements, `VACUUM ANALYZE` |
| Réglages Spark | Ceux du projet : mode local, 2,5 Go pour la JVM, 8 partitions |
| Données | Générateur du projet, graine 42, date fixe, sans anomalie : tickets, événements et évaluations avec toutes leurs colonnes |
| À chaud | Un essai écarté, puis médiane de trois essais |
| À froid | Moteur redémarré et fichiers retirés du cache disque avant chaque requête ; un seul essai |
| Équivalence | Résultats comparés entre toutes les exécutions, écart relatif maximal de 10⁻⁹ : **identiques pour les 18 couples requête et volume** |
| Mémoire | Mémoire du conteneur relevée environ dix fois par seconde, hors cache disque |

## Volumes

| Tickets | Lignes au total | PostgreSQL, index compris | Delta Lake | Chargement PostgreSQL | Chargement Spark |
|---:|---:|---:|---:|---:|---:|
| 10 000 | 50 312 | 7,4 Mo | 1,2 Mo | 0,9 s | 23,87 s |
| 100 000 | 503 464 | 72,0 Mo | 11,8 Mo | 2,83 s | 21,16 s |
| 1 000 000 | 5 034 076 | 713,8 Mo | 116,6 Mo | 27,5 s | 41,9 s |

Le stockage en colonnes compressé de Delta prend environ six fois moins de place. L'écart est amplifié par nos
textes synthétiques, très répétitifs. Le chargement Spark comprend la première exécution d'une JVM froide.

## Durées à chaud, 4 cœurs

### 10 000 tickets

| Opération | PostgreSQL (s) | Spark (s) | Le plus rapide |
|---|---:|---:|---|
| Comptage simple par action | 0,01 | 1,21 | PostgreSQL × 109 |
| Moyenne et 9e décile de durée | 0,06 | 0,98 | PostgreSQL × 15,3 |
| Jointure et verdict SLA | 0,05 | 1,33 | PostgreSQL × 26,7 |
| Cube à 4 dimensions | 0,13 | 0,98 | PostgreSQL × 7,8 |
| Fonction de fenêtre sur les événements | 0,06 | 0,96 | PostgreSQL × 14,9 |
| Un ticket et son historique | 0,5 ms | 0,87 | PostgreSQL × 1738 |

### 100 000 tickets

| Opération | PostgreSQL (s) | Spark (s) | Le plus rapide |
|---|---:|---:|---|
| Comptage simple par action | 0,05 | 0,79 | PostgreSQL × 15,6 |
| Moyenne et 9e décile de durée | 0,26 | 1,46 | PostgreSQL × 5,5 |
| Jointure et verdict SLA | 0,42 | 2,58 | PostgreSQL × 6,2 |
| Cube à 4 dimensions | 0,60 | 1,12 | PostgreSQL × 1,9 |
| Fonction de fenêtre sur les événements | 0,70 | 1,26 | PostgreSQL × 1,8 |
| Un ticket et son historique | 0,4 ms | 0,81 | PostgreSQL × 2018 |

### 1 000 000 de tickets

| Opération | PostgreSQL (s) | Spark (s) | Le plus rapide |
|---|---:|---:|---|
| Comptage simple par action | 0,57 | 2,29 | PostgreSQL × 4,0 |
| Moyenne et 9e décile de durée | 2,69 | 3,85 | PostgreSQL × 1,4 |
| Jointure et verdict SLA | 5,32 | 3,68 | Spark × 1,4 |
| Cube à 4 dimensions | 9,36 | 3,20 | Spark × 2,9 |
| Fonction de fenêtre sur les événements | 7,12 | 4,66 | Spark × 1,5 |
| Un ticket et son historique | 0,4 ms | 0,70 | PostgreSQL × 1756 |

## Durées à froid, 1 000 000 de tickets

| Opération | PostgreSQL (s) | Spark (s) | Le plus rapide |
|---|---:|---:|---|
| Comptage simple par action | 1,18 | 12,71 | PostgreSQL × 10,7 |
| Moyenne et 9e décile de durée | 3,85 | 23,21 | PostgreSQL × 6,0 |
| Jointure et verdict SLA | 6,02 | 27,37 | PostgreSQL × 4,6 |
| Cube à 4 dimensions | 11,02 | 19,11 | PostgreSQL × 1,7 |
| Fonction de fenêtre sur les événements | 21,29 | 27,46 | PostgreSQL × 1,3 |
| Un ticket et son historique | 0,02 | 12,75 | PostgreSQL × 543 |

Il faut y ajouter le démarrage de Spark, 14 à 23 s selon les essais. Un traitement Spark isolé et court coûte donc
beaucoup plus cher qu'une requête PostgreSQL. L'avantage n'apparaît que sur un traitement long ou un processus déjà lancé.

## Effet du parallélisme, 1 000 000 de tickets, à chaud

| Opération | Spark 1 cœur | 2 cœurs | 4 cœurs | Gain de 1 à 4 | PostgreSQL, 1 puis 4 processus autorisés | Processus PostgreSQL réellement lancés |
|---|---:|---:|---:|---:|---:|---:|
| Comptage simple par action | 1,50 | 1,44 | 2,29 | × 0,7 | 1,11 puis 0,57 | 4 |
| Moyenne et 9e décile de durée | 8,05 | 3,50 | 3,85 | × 2,1 | 2,45 puis 2,69 | 1 |
| Jointure et verdict SLA | 6,61 | 4,27 | 3,68 | × 1,8 | 5,24 puis 5,32 | 1 |
| Cube à 4 dimensions | 4,97 | 3,97 | 3,20 | × 1,6 | 8,43 puis 9,36 | 1 |
| Fonction de fenêtre sur les événements | 11,08 | 5,65 | 4,66 | × 2,4 | 6,00 puis 7,12 | 1 |

Avec quatre cœurs, Spark gagne d'un facteur 1,6 à 2,4 sur les quatre traitements longs, loin du maximum
théorique de 4 : lecture, regroupement final et échauffement de la machine limitent le gain. Sur le comptage,
trop court, ajouter des cœurs n'apporte rien et les essais sont dispersés.

PostgreSQL n'a parallélisé que ce comptage. Pour les autres requêtes, son planificateur a gardé un seul processus,
même avec quatre autorisés. Pour le cube, le parallélisme n'explique pas tout : Spark est déjà plus rapide avec un
seul cœur de calcul (4,97 s contre 8,43 s). Le stockage en colonnes et le regroupement en mémoire y contribuent
probablement ; nous n'avons pas mesuré leur part. « 1 cœur » limite les tâches Spark, pas les fils internes de Java.

## Mémoire

À un million de tickets, Spark a occupé jusqu'à 2350 Mo, PostgreSQL jusqu'à 870 Mo.

## Ce que ces mesures ne disent pas

- **Parallélisme local n'est pas cluster.** Quatre cœurs d'un même ordinateur ne montrent ni échanges réseau, ni
  tolérance aux pannes, ni montée en charge sur plusieurs machines.
- Un portable chauffe et ralentit : les essais varient, parfois du simple au double. Seuls les écarts nets comptent.
- Un spécialiste pourrait accélérer PostgreSQL par des index couvrants, des vues matérialisées ou un réglage du
  planificateur. Spark a aussi ses réglages ; aucun des deux n'a été optimisé pour gagner.
- Le million de tickets reste synthétique.

## Traitement complet d'un million de tickets

L'essai du 19 décembre avait fait passer un million de tickets par toute la chaîne : 5 047 642 lignes dans Bronze, 10 508
en quarantaine, 992 005 tickets dans Gold, entraînement compris, en 767 s. La [trace brute](essai_1M_20261219.txt) a été retrouvée.
Cet essai n'a pas été refait le 22 décembre.

## Pourquoi garder Spark dans ce projet

Le besoin actuel, environ 100 000 tickets, ne l'exige pas pour la seule vitesse. Il se justifie par trois raisons
vérifiables : le même code traite l'historique et le flux Kafka, l'apprentissage MLlib se fait sur les mêmes tables,
et le passage de 100 000 à un million de tickets a été mesuré sans changer le code. Le cahier des charges l'impose aussi.
