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

Le fichier `users.parquet` de l'export n'est pas chargé : aucune analyse ne l'utilise (minimisation).

### T10 · Airflow

RESULTAT_T10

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

