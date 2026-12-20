# Audit final de la plateforme

État vérifié le 20 décembre 2026, branche `feature/professional-decision-platform`. Données synthétiques. Chaque
résultat vient d'une exécution réelle sur un portable à 4 cœurs et 16 Go de RAM.

## Conclusion

La plateforme fonctionne de bout en bout et tient une démonstration. Elle **n'est pas prête pour une exploitation
commerciale** : une seule machine, des données simulées, pas de TLS et pas d'alerte automatique.

## Vérifications par composant

| Composant | Vérification faite | Résultat |
|---|---|---|
| Debezium, Kafka | Comparaison de 15 066 messages conservés dans Bronze | Aucun doublon, aucun manque |
| Spark Streaming | Reprise après 12 h 17 d'arrêt, renouvellements sous charge | Retard rattrapé en 4 minutes ; environ 80 s de plus par renouvellement |
| Delta Lake | 100 231 tickets Silver comparés à la source | Identifiants uniques ; état identique pour les 2 993 tickets comparés |
| Great Expectations | Rejoué par le DAG | Les anomalies injectées sont détectées ; lignes fautives en quarantaine avec un motif |
| Airflow | DAG entier, flux en pause | 14 tâches sur 14, sans nouvel essai, 35 minutes |
| MLflow | Registre relu après le DAG | Version 4 en service, version 6 candidate |
| Grafana | Requête de chaque panneau exécutée | 13 panneaux sur 13 |
| ResolveIQ | Tous les écrans de 375 à 1440 pixels, 15 gestes réels | Aucun débordement, aucune erreur JavaScript |
| Comptes et rôles | Matrice rôle × route testée sur l'API | Accès interdits refusés par le serveur |
| Streamlit | Conservé, démarré en parallèle | Secours disponible |

Le réentraînement du DAG a produit un candidat **équivalent** au modèle en service (PR-AUC 0,776 pour les deux, sur
les mêmes tickets récents). Le modèle en service n'a donc pas changé.

## Défauts trouvés et corrigés pendant l'audit

| Défaut | Effet | Correction |
|---|---|---|
| Airflow planifiait avant d'avoir lu la nouvelle version du DAG | Une exécution en retard, créée avec 12 tâches sur 14, se bloquait à la fin | Définition enregistrée avant le démarrage du planificateur |
| La mémoire de Spark n'était mesurée qu'au repos | Aucune protection sous activité soutenue | Contrôle au début de chaque micro-lot, avant toute écriture ; 4 tests ajoutés |

L'exécution bloquée reste visible en échec dans l'historique d'Airflow : elle n'a pas été effacée.

## Tests automatiques

`scripts/test.ps1`, sur le code final, flux en pause :

| Suite | Réussis |
|---|---|
| Chaîne Spark, qualité, Machine Learning, flux | 43 sur 43 |
| API, rôles, comptes, cohérence des chiffres | 36 sur 36 |
| Interface React | 11 sur 11 |
| **Total** | **90 sur 90** |

## Limites restantes

**Données et modèle**

- Données simulées : aucune performance ne préjuge de données réelles. Le jeu réservé partage le même générateur.
- La charge actuelle dépasse ce que le modèle a connu : il classe encore bien les tickets, mais ses pourcentages
  sont moins fiables (jusqu'à 9 points d'écart certaines semaines).
- 21 % des dépassements ne sont pas signalés à la création. C'est la contrepartie du seuil choisi.
- La régression de Poisson fait mieux que la moyenne de 4 semaines sur le jeu réservé, mais pas en validation. Le
  choix n'a pas été changé après coup.
- Les coûts du simulateur sont hypothétiques. L'effet réel d'une intervention n'est pas mesurable ici.

**Technique**

- La fuite de mémoire de Spark est contenue, pas supprimée.
- Compter 2 à 3 minutes entre la création d'un ticket et son affichage, parfois 80 s de plus.
- Un seul nœud Spark et un seul courtier Kafka : aucune tolérance à une panne matérielle.
- Le DAG complet et le flux n'ont pas été lancés ensemble dans cette version : la mémoire serait trop juste. Le DAG
  est prévu la nuit ; sur ce PC, mettre le flux en pause pendant son exécution.
- Un lot rejoué après un arrêt apparaît deux fois dans le journal des lots : le nombre d'événements sur 24 h peut
  être légèrement surestimé. Les données elles-mêmes ne sont pas dupliquées.
- Mettre le PC en veille interrompt les traitements ; ils reprennent au réveil.

**Sécurité**

- Ni TLS, ni double authentification, ni récupération de mot de passe. Usage local uniquement.
- L'effacement d'un client n'atteint ni Bronze, ni Kafka, ni les anciennes versions Delta.

## Si Docker Desktop refuse de démarrer

Après un arrêt brutal, des fichiers de connexion périmés peuvent bloquer Docker. Ne **jamais** choisir « Reset to
factory defaults », qui efface les volumes. Le 20 décembre, il a suffi de quitter Docker Desktop, puis de renommer,
sans les supprimer, les dossiers `%LOCALAPPDATA%\Docker\run` et `%LOCALAPPDATA%\docker-secrets-engine`.
