# ResolveIQ · Contrôle du cahier officiel et validation technique

> Document du 20 décembre, conservé tel quel. État à jour : [validation finale du 22 décembre](VALIDATION_FINALE_20261222.md).

20 décembre 2026 · Révision de l’audit initial · Référence Git protégée `codex/securite-avant-corrections`, caef58e. Seul changement non committé avant intervention, le premier audit a aussi été copié séparément hors dépôt. Aucun secret dans la sauvegarde.

## 1. Cahier officiel

Source lue intégralement, **Cahier des charges – Projet Processus Decisionnel BigData**, deux pages. La numérotation T et A est celle de l’audit. Les formulations sont regroupées par critère vérifiable, sans compter deux fois le rappel d’une exigence. Le PDF ne fournit ni points ni pondération.

✅ Vérifié sur le périmètre pédagogique · 🟡 partiel · ⚪ preuve à fournir · 🔴 manquant dans le dépôt. Les preuves de la première campagne sont complétées par les essais ci-dessous. Une exigence satisfaite pour une démonstration ne certifie pas une installation en production.

### Exigences techniques obligatoires pour le choix Lambda

|Réf. et page|Attendu officiel|Implémentation, preuve et démonstration|État et limite|
|---|---|---|---|
|T01 p. 1 §1|Plateforme de bout en bout sur un cas métier|Montrer le ticket 1000005381 du PostgreSQL de démonstration jusqu’à sa fiche React|✅ parcours chronométré|
|T02 p. 1 §1–2|Ingestion en flux avec Kafka Connect, Debezium ou NiFi, au moins une source flux ou CDC|ingestion/register_connector.py, pgoutput, tâche RUNNING, sujet tickets Kafka à 3 partitions, offset observé|✅ NiFi non requis|
|T03 p. 1–2|Delta Lake ou Iceberg et trois couches|spark/jobs/bronze_batch.py, spark/silver.py, spark/gold.py. Lire les numéros de commits Delta du même ticket|✅ Delta choisi|
|T04 p. 2 §3|Bronze brut sans perte, heure et source|Parquet batch avec _file, _load_id, _source et _ingested_at. CDC avec valeur, clé, partition, offset et horodatages|🟡 les tombstones Kafka nuls sont filtrés après l’enveloppe de suppression. Batch convertit les champs déclarés en chaînes. Documenter la fidélité métier plutôt que promettre une copie binaire|
|T05 p. 1–2|Silver typé, nettoyé, dédupliqué et conforme avec Great Expectations à l’entrée|quality/validate.py, quality/rules.py et spark/silver.py. Montrer rapports, motifs et MERGE. Contrôles d’unicité et tests de versions tardives|✅ voir résultats de tests. Conflits à timestamp égal encore à spécifier|
|T06 p. 2|Gold agrégé pour SQL, ML et dashboard|spark/gold.py, fact_tickets, ml_features, kpi_global et tables de service. Comparer file et indicateurs|✅ publications successives, fraîcheur différente selon table|
|T07 p. 1–2|Cube Spark SQL ou équivalent|CUBE mois, catégorie, priorité initiale et grouping_id, écran Analyse et tests de totaux|✅ ROLLUP additionnel, non exigé séparément|
|T08 p. 1–2|Lambda ou Kappa justifiée, batch, temps réel et réconciliation des deux voies dans Gold|docs/ARCHITECTURE.md, spark/gold.py, serving.reconciliation. Historique Parquet et événements récents, mêmes fonctions Silver et Gold. Montrer les origines mixtes sans les doubler|✅ le rejeu après changement de logique est une preuve imposée à Kappa uniquement|
|T09 p. 1 §1–2|Entraîner et évaluer au moins un modèle Spark MLlib avec feature engineering|ml/features.py, ml/train.py, version 4, métriques de validation, tests ML et artefacts MLflow|✅ entraînement antérieur préservé|
|T10 p. 1 §1|Orchestrer toute la chaîne dans un DAG Airflow|airflow/dags/supportai_pipeline.py, dernier run manuel 14/14. Du contrôle des sources à celui du dashboard, train et prédictions compris|🟡 le flux permanent est lancé par Compose et contrôlé par le DAG. Expliquer cette frontière. Une exécution planifiée complète reste à démontrer|
|T11 p. 1 §1|Suivi MLflow|ml/train.py, ml/promote.py. Montrer runs, artefacts, champion 4 et candidat 6|✅ pas de promotion durant les essais|
|T12 p. 1 §1|Dashboard métier Superset ou équivalent|frontend/src/pages, api/main.py, Chrome sur les trois rôles|✅ React remplit la fonction demandée|
|T13 p. 1 §1|Monitoring temps réel Grafana|grafana/dashboards/supportai-monitoring.json et scripts/check_grafana.py, 13 requêtes de panneaux valides|✅ le retard est partiel, voir mesure de bout en bout|
|T14 p. 1 §1|Catalogue de métadonnées|governance/catalog.yml, spark/jobs/catalog.py, 51 entrées publiées, écran Qualité|✅ décompte vérifié|
|T15 p. 1 §1|Sécurité|api/auth.py, rôles PostgreSQL et contrôles API d’accès, sessions et refus d’écriture sur base isolée|✅ démonstration locale. Pas de certification de sécurité|
|T16 p. 1 §1–2|Mesures RGPD|governance/RGPD.md, pseudonymisation, suppression Silver et minimisation|🟡 historique Bronze, versions Delta, quarantaine, journal de connexions et Kafka à traiter dans une politique d’effacement complète. Aucune purge exécutée|
|T17 p. 1 §2|Données réelles ou réalistes, volume justifiant un traitement distribué|data_generator/generate_history.py et live_activity.py. Environ 100 000 faits actifs. Le million correspond au profil scale historique|🟡 réalisme simulé et charge expérimentale. Spark local, absence de comparaison indépendante démontrant le besoin de distribution|
|T18 p. 1 §2|Faisabilité en local Docker Compose|Services et interfaces locaux, suivi de charge et reprise par checkpoint|✅ sous contraintes, traitements lourds séquencés|

**Résultat technique selon ce découpage** · 14 critères démontrés sur 18, soit 77,8 % en lecture stricte, 4 partiels, 0 absent et 0 sans preuve. Ce taux est un indicateur interne, pas une note officielle. Aucun dénominateur académique n’est mélangé à ce calcul.

### Organisation et livrables obligatoires, hors évaluation du code

|Réf. et page|Demande du professeur|Preuve ou action restant à l’équipe|
|---|---|---|
|A01 p. 1–2 §2|Sujet validé avant développement et distinct des autres groupes sauf accord|⚪ validation déclarée par l’étudiante, chronologie et unicité non contrôlables par Git|
|A02 p. 1 §2|Trinôme et répartition explicite entre ingestion/lakehouse/qualité, analytics/ML et orchestration/visualisation/gouvernance|⚪ un auteur Git ne démontre pas la composition de l’équipe|
|A03 p. 1 §2|Fiche de proposition d’une page, 1 titre et problème, 2 nature, volume et accès aux sources, 3 architecture justifiée, 4 question et KPI, 5 données personnelles et mesures, 6 rôles et stack|⚪ fiche originale non identifiée, ne pas la reconstituer artificiellement|
|A04 p. 2 §4|Dépôt Git, README, docker-compose et données ou générateur|✅ dépôt local, README.md, docker-compose.yml, data_generator. GitHub public non imposé|
|A05 p. 2 §3–4|Rapport de 15 à 20 pages avec problème, schéma des composants, flux et couches, choix et justification, résultats ML, gouvernance, RGPD et limites|⚪ schéma disponible dans docs/ARCHITECTURE.md, rapport académique non modifié|
|A06 p. 2 §4|Support de 10 à 15 diapositives|⚪ hors phase de correction, non produit|
|A07 p. 2 §4|Démonstration directe de l’ingestion au dashboard|🟡 répétition réalisée, prestation devant professeur à venir|
|A08 p. 2 §4|Fiche de contribution individuelle|🔴 docs/CONTRIBUTIONS.md vierge, réservée aux auteurs|

**Conseils et alternatives.** Les lignes « adapté quand » et « risque à traiter » aident à justifier le choix. Le partage des transformations réduit le risque de divergence de Lambda. Le mode local est explicitement prévu. Aucun plafond de latence, minimum chiffré de tickets, nombre de tests, seuil d’accuracy, outil de slides, Streamlit, simulateur ou infrastructure multi-machine ne figure parmi les obligations. L’absence de l’un de ces suppléments ne constitue pas un écart au PDF.

## 2. Décision ML

Le seuil porte sur le **risque à la création**. La file d’intervention utilise une autre régression, conditionnée par le délai consommé, la prise en charge et la priorité. Son seuil d’urgence ne doit pas être remplacé par un seuil du modèle initial.

### Comparaison à seuil identique

Mêmes 15 224 tickets de réserve déjà examinés, mêmes labels et coûts, comparaison rétrospective des matrices de serving.ml_courbes. Aucune sélection sur cette réserve.

|Seuil fixé|Version|VP|FP|FN|VN|FP + 3 FN|
|---|---|---:|---:|---:|---:|---:|
|25 %|2|6 958|5 028|368|2 870|6 132|
|25 %|4|6 926|4 734|400|3 164|5 934|
|48 %|2|5 810|2 686|1 516|5 212|7 234|
|48 %|4|5 794|2 536|1 532|5 362|7 132|

À seuil égal, la v4 coûte 198 ou 102 unités de moins sur cet historique. Le surcoût initial de 1 000 unités (+16,31 %) compare deux **politiques**. Décomposition possible en gardant d’abord 25 %, gain de 198 pour le changement de version, puis surcoût de 1 198 pour le passage à 48 % sur v4. Il manque les prédictions de validation historiques de v2 dans les courbes publiées. Ne pas les remplacer par la régression simple d’un autre entraînement.

Un faux positif mobilise une intervention inutile. Un faux négatif peut entraîner escalade, pénalité et insatisfaction. Trois pour un est une hypothèse de config/platform.yml, sans mesure comptable. Avec des probabilités parfaitement calibrées, coûts nuls pour les décisions correctes et actions illimitées, l’indifférence intervient quand 1 × (1 − p) = 3 × p, donc à 25 %. Le rapport de coûts qui inverse le classement des deux politiques historiques vaut 2 492 / 1 164 ≈ 2,14.

### Sélection uniquement sur les prédictions de validation hors apprentissage

[101 seuils et matrices de la v4](seuils_validation_v4.csv). Chaque ligne agrège les trois fenêtres de validation temporelle, 41 895 observations dont 12 318 positives. Le seuil 1 n’émet aucune alerte, précision indéfinie dans le CSV. Les volumes moyens divisent le total d’alertes par la somme des durées des fenêtres, environ 228 jours. La fonction days_of de l’entraînement compte les dates distinctes, le simulateur utilise les durées exactes. Les cinq seuils enregistrés et recalculés concordent ici.

|Objectif|Seuil|Précision|Rappel|F1|FP|FN|Coût|Alertes/j|
|---|---:|---:|---:|---:|---:|---:|---:|---:|
|Rappel ≥ 90 %|15 %|46,57 %|90,51 %|0,615|12 792|1 169|16 299|105,00|
|Coût minimal sans contrainte|24 %|54,34 %|80,75 %|0,650|8 357|2 371|15 470|80,27|
|F1 maximal|32 %|60,34 %|72,45 %|0,658|5 867|3 393|16 046|64,87|
|Précision ≥ 70 %, en service|48 %|70,34 %|55,63 %|0,621|2 889|5 466|19 287|42,72|
|Coût minimal, moyenne ≤ 24/j|66 %|80,04 %|35,48 %|0,492|1 090|7 948|24 934|23,95|

Baisser à 24 % réduit le coût apparent de validation de 3 817 unités (19,79 %) mais nécessite plus de trois fois la capacité. Le scénario à 66 % respecte la moyenne au prix de 2 482 omissions supplémentaires par rapport au seuil actuel. Un plafond moyen ne garantit aucune journée. La nouvelle fonction constrained_threshold minimise le coût parmi toutes les solutions admissibles, puis départage par oublis et fausses alertes. Elle peut diverger du premier seuil faisable même si les deux valent 66 % ici. Test unitaire dédié.

**Décision** · garder le champion v4 et son seuil de 48 % comme signal initial. Séparer alerte et intervention. Conserver la file actualisée pour arbitrer les places disponibles. Le simulateur démarre sur la validation, calcule le coût sous capacité et distingue les historiques déjà consultés. Aucun nouveau score, aucun remplacement, aucun gain déployé revendiqué.

### Capacité et calibration

À deux interventions par heure de 8 h à 20 h UTC, plafond de 24 par jour. Dans le rejeu de validation, tickets qui auraient dépassé parmi ceux retenus, selon serving.ml_priorisation.

|Règle|Interventions|Dépassements ciblés|Coût simulé si tout ticket ciblé est sauvé|
|---|---:|---:|---:|
|Priorité seule|5 401|1 788|35 203|
|FIFO|5 400|2 709|31 518|
|Risque initial|5 396|3 285|29 210|
|Échéance proche|5 400|3 988|26 402|
|Risque actualisé pondéré par priorité|5 399|3 727|27 445|
|Risque actualisé|5 399|4 282|25 225|

Calcul de sensibilité, interventions moins dépassements ciblés plus trois fois les autres dépassements. Le gain simulé de 1 573 cas ciblés contre FIFO suppose une action possible au moins une heure avant l’échéance. Les règles d’éligibilité, les 48 h de mise en régime et les horaires diffèrent de l’alerte initiale. Les coûts des deux tableaux ne se comparent pas directement. Les paramètres du risque actualisé proviennent aussi du développement. Ce rejeu ne constitue pas une preuve indépendante.

Calibration initiale v4 en validation, Brier 0,141 et ECE 0,0095. Dans la tranche 20–30 %, risque moyen 24,69 %, fréquence 26,42 % sur 4 844 tickets. Dernière semaine publiée du 13 au 20 décembre, 1 850 tickets, seulement 77,7 % avec verdict, AUC 0,815 et ECE 0,0844. La censure des tickets récents limite la comparaison. Variables en dérive, stock ouvert, taux récent de dépassement, consommation SLA, arrivées et charge nette. PSI du score 2,16. Les régimes simulés de forte charge justifient une surveillance. Le score actualisé n’hérite pas de la calibration du premier modèle. La fiche du ticket témoin affichait 74 % initial et 70 % actuel. Deux modèles conditionnels peuvent différer dès les premières minutes.

**Protocole prospectif proposé avant toute promotion** · figer version, coûts 1/3, seuils 24/48/66 %, référence échéance et classement actualisé. Observer les 28 premiers jours complets futurs à partir du 21 décembre 2026 UTC, attendre les 48 h maximales de maturation après la dernière création, exclure toute période sans collecte continue et déclarer les interruptions. Mesurer par jour le coût réalisé sous 2 places/h, les dépassements ciblés, les excès de capacité, la calibration et les intervalles par rééchantillonnage de jours. Ne promouvoir sur ce critère que si le coût diminue à capacité égale avec un intervalle à 95 % de la différence entièrement sous zéro. Aucun jeu futur prétendument évalué aujourd’hui.

## 3. Mesure de bout en bout

Création via le même Simulator.create que scripts/trace_ticket.py, sur la source fictive du projet. Lecture des fichiers ajoutés par le journal Delta et des valeurs de l’enveloppe CDC avec PyArrow pour éviter une seconde JVM. Observation des tickets ouverts en lecture autocommit à une seconde, puis attente de la ligne réelle filtrée dans Chrome sur le port 18600. Les trois tickets créés restent dans la base de démonstration.

|Étape du ticket 1000005381|Heure UTC le 20 décembre|Délai cumulé|
|---|---|---:|
|Création source PostgreSQL|16:43:44,199|0 s|
|Horodatage source de l’enveloppe WAL|16:43:44,203|0,004 s|
|Traitement Debezium, ts_ms|16:43:44,230|0,031 s|
|Timestamp du record Kafka, partition 2, offset 1765|16:43:44,602|0,403 s|
|Début du lot Spark, _ingested_at|16:44:33,184|48,985 s|
|Bronze cdc, commit 162|16:44:35,344|51,145 s|
|Silver tickets, commit 175|16:44:40,999|56,800 s|
|Gold fact_tickets, commit 204|16:45:04,842|80,643 s|
|Horodatage predicted_at|16:45:38,288|114,089 s|
|Prédiction Delta, commit 109|16:45:41,101|116,902 s|
|Première lecture PostgreSQL avec score 0,73685464|16:46:02,506|138,307 s|
|Ligne visible dans React|16:46:19,890|155,691 s|

La première observation SQL donne une borne supérieure de la visibilité. Le timestamp Kafka ne mesure pas un acquittement du broker. predicted_at indique l’horloge logique du calcul. L’intervalle final de 17,38 s inclut rafraîchissement React, cache et réseau. Ce ticket ne suffit pas à établir un percentile. Le lot 162 indique environ 62,25 s dans monitoring.stream_batches, ce qui exclut une grande partie du délai réel. L’horloge des mesures ci-dessus est UTC. Chrome et Node ont rendu différemment une même heure en Africa/Casablanca, écart d’une heure sur la date examinée. Vérifier les versions des bases de fuseaux avant de comparer des captures locales.

**Incident de mesure** · pour le ticket précédent 1000005377, une sonde d’audit avait conservé un verrou de lecture PostgreSQL entre deux requêtes. L’échange de table de publication a attendu et Chrome a reçu une erreur 503 sur les tickets. La connexion de mesure seule a été fermée après identification du blocage. Le ticket a ensuite été servi. Temps de 123,2 s écarté de la référence. La seconde mesure utilise autocommit. Éviter les transactions de lecture longues sur serving. Le mécanisme DROP/RENAME est atomique par table, pas pour toutes les tables à la fois.

Lecture ponctuelle de serving.tickets_ouverts, 754 lignes, 754 clés, 25 tickets avec première résolution déjà connue, aucun statut fermé ou résolu et aucun score initial manquant. Une première résolution à l’échéance reste conforme. Après réouverture le verdict et le risque initial restent historiques, le risque actualisé est absent.

## 4. Changements vérifiables

|Fichiers|Correction|Critère de réussite|
|---|---|---|
|decision/simulate.py, api/simulator.py, frontend/src/pages/Simulator.tsx|Coût minimal sous capacité moyenne, validation par défaut, distinction entre rejeu horaire et simulation de seuil|Sélection 66 % dans Chrome et comparaison directe à tous les candidats admissibles dans test_api.py|
|frontend/src/pages/Models.tsx|Retrait des assurances automatiques sur le classement et l’indépendance de la réserve, gestion des séries vides|Afficher seulement les mesures disponibles et leurs limites|
|api/overview.py, components/Shell.tsx, pages/Forecast.tsx|Séparer lecture, calcul global et période prévue. Un heartbeat actif ne masque plus un ancien calcul|Tests API métier et React sur le cas actif et ancien|
|api/technical.py, pages/Supervision.tsx|Ne plus calculer d’attente négative au redémarrage. Indiquer la fin de Silver et le périmètre du retard|Offset final observé à zéro face à 15 463 lus au démarrage, état inconnu désormais|
|frontend/src/app.test.tsx|Le premier rendu différé chargeait le vrai module ECharts via le mock partiel. Échec reproduit à 5 116 ms. Import partagé en préparation, route toujours chargée à la demande|Même assertion « 1 immédiat », même délai de recherche 5 s, suites repassées|
|ml/predict.py, spark/jobs/stream.py|Cache borné à un pipeline MLlib par session, version et contenu de métadonnées. Libération bloquante en finally des prédictions et du lot|Test du nombre de chargements et invalidation par version et session. Aucun relèvement mémoire|

L’optimisation évite de relire le même pipeline MLlib depuis le disque à chaque lot. Elle suppose qu’une version publiée est immuable. Le ramasse-miettes et le renouvellement restent nécessaires. Les plans Delta ne font pas l’objet d’une preuve de libération totale. Le déploiement des modifications du worker intervient au démarrage d’un nouveau processus. Ne pas attribuer une évolution du tas au seul cache sans comparaison contrôlée.

## 5. Répétition et stabilité

[35 relevés de la répétition](mesures_30min.csv) entre 16:38:42 et 17:09:17 UTC, soit 30 min 35 s. Neuf services en marche, Airflow arrêté selon le profil de démonstration. Cette fenêtre couvre le flux réel, la sonde perturbatrice du premier ticket, la navigation sur le service existant et la vérification des corrections sur l’instance isolée. Elle ne constitue pas 30 minutes sur la seule image web finale, mise en service ensuite.

|Mesure|Résultat|
|---|---|
|Santé de l’API|35/35 HTTP 200. Le 503 sur les tickets pendant le blocage de lecture reste un incident distinct|
|RAM Windows disponible échantillonnée|1 138 à 2 137 Mio pendant la répétition|
|Streaming Docker|376 à 2 166 Mio sur 2 304. Pointe de 663,55 % CPU cumulée sur plusieurs cœurs|
|JVM et mémoire native|Tas après GC échantillonné jusqu’à 52,9 %, mémoire anonyme du conteneur jusqu’à 84,9 %. Les relevés de sortie sont plus élevés|
|Flux|Lots 159 à 172, 80 événements, 0 rejet et 0 version intermédiaire comptée. Retard Silver médian 53,89 s, moyen 72,31 s|
|Publications terminées dans la fenêtre|13 Gold rapides, moyenne 64,32 s, et 2 Gold complets, moyenne 146,05 s. Un traitement peut avoir commencé avant la fenêtre|
|Renouvellements|16:49:15 à 76 % du tas et 84 % du conteneur, puis 17:03:13 à 67 % et 85 %|
|Effet observé|Lots de reprise 164 et 170 avec retards Silver de 228,52 et 192,17 s. Autres lots 49,30 s en moyenne, soit environ 161 s d’écart moyen. Comparaison descriptive|

Le message Spark ERROR associé à RenewalNeeded correspond au report d’un lot avant écriture. Le lot 164 a ensuite été committé et les checkpoints ont dépassé 171. Le seuil de 55 % est contrôlé entre lots et ne limite pas le pic pendant un calcul complet. Le RSS Java ponctuel de 1 706 876 Kio inclut tas, code et allocations natives. La mesure cgroup anon inclut aussi Python. Pas de profil NMT précis ni de preuve de disparition d’une fuite Delta. Les limites mémoire sont inchangées.

**Trace reproductible.** scripts/trace_ticket.py utilise PyArrow déjà présent et lit les ajouts des journaux Delta locaux sans lancer de JVM supplémentaire. La connexion de lecture est en autocommit. Relecture des quatre commits du ticket témoin et contrôle avec un identifiant absent. Puis mesure directe du troisième ticket fictif 1000005403, Debezium 0,120 s, Kafka 0,166 s, Spark 7,519 s, Bronze 8,731 s, Silver 13,796 s, Gold 36,166 s, prédiction 136,492 s et PostgreSQL 147,205 s. Ce troisième chronométrage s’arrête à la base.

**Parcours.** Pendant le flux sur 18600, Chrome a ouvert les trois menus, les alertes, la fiche filtrée, Risques, Simulateur, Équipes, Analyse, Modèles, Qualité, Supervision et Comptes, puis relu dix pages du responsable à environ 47 secondes d’intervalle. Sur le serveur corrigé temporaire 18609, Chrome a confirmé la sélection à 66 %, les dates de prévision, la dérive de cinq variables sur neuf et la supervision. Cette base isolée est une photographie des tables de publication et de suivi.

## 6. Tests et déploiement

|Suite finale|Réussis|Échecs|Non exécutés|
|---|---:|---:|---:|
|Python hors API, dont Spark, Silver, Gold, prévision, ML, décision, garde mémoire et générateur|48|0|0|
|API FastAPI et intégration PostgreSQL|36|0|0|
|Frontend Vitest|12|0|0|
|**Total distinct**|**96**|**0**|**0**|

Les tests légers rejoués dans la suite intégrale ne sont comptés qu’une fois. Les 90 tests historiques et six nouveaux cas correspondent aux 96 tests collectés. TypeScript, Vite, image Docker, panneaux Grafana, contrôles d’intégrité et navigation Chrome ne sont pas ajoutés au total.

- Python exécuté dans l’image platform:local, conteneur sans réseau, répertoires de code en lecture seule, lac de test temporaire, un cœur et plafond de 2 100 Mio. Commande pytest sur tests avec exclusion de test_api.py, cache désactivé. Les 33 avertissements ne constituent pas des échecs. Le test landmark ajuste un petit modèle jetable sur 1 200 observations artificielles pour comparer le calcul Spark et celui de l’API. Aucun entraînement du champion ou du candidat. Les scénarios Silver rejouent la même version puis une plus ancienne. Les tests Gold vérifient le SLA et l’absence d’information future.
- L’automatisation a refusé la première commande de maintenance qui aurait arrêté activity et streaming sans restauration garantie. Aucun de ces deux services n’a été arrêté. Le test isolé a commencé lorsque Spark était au repos puis le flux normal a repris son activité. La mémoire libre Windows est descendue ponctuellement à environ 478 Mio après la répétition. Ne pas lancer ces tests pendant la soutenance.
- API testée avec un PostgreSQL 17 éphémère en mémoire, tables serving et monitoring copiées par pg_dump, base de comptes indépendante et comptes de démonstration. Les tests de cycle de vie et d’interdiction d’écriture ont porté uniquement sur cette instance. Première passe après ajout du scénario, 35 succès et une assertion de cardinalité devenue obsolète. La vérification porte désormais sur les six identifiants, leur nombre exact et le minimum contraint de validation même lorsque la restitution demandée est le test. Deux passages complets ensuite au vert. Conteneurs temporaires terminés.
- Vitest du projet et tsc --noEmit, puis vite build dans un répertoire temporaire. Après modification du texte de dérive, TypeScript a identifié un import inutilisé. Import retiré et build relancé avec succès. Image reconstruite avec docker compose build resolveiq. Image précédente conservée localement sous supportai-bigdata/resolveiq:avant-caef58e. Seul le conteneur web a été remplacé lors du déploiement, avec une courte transition hors fenêtre de mesure. État healthy et empreintes SHA-256 concordantes pour les trois modules API modifiés.
- Sur le port 18600 après mise en service, connexion des trois rôles, seuil contraint à 66 %, dates du 20 au 26, dérive cinq sur neuf, supervision et comptes, trois déconnexions HTTP 204. La file affiche 78 hors délai + 80 immédiats + 308 élevés + 134 à surveiller + 96 normaux = 696. En SQL 696 clés distinctes, aucun statut fermé ou résolu et aucun score initial absent.
- Airflow relancé temporairement après vérification de l’absence de tâches en attente. Scheduler et métabase healthy, DAG actif non suspendu, zéro erreur d’import, dernière exécution manuelle complète 14/14. Prochaine échéance affichée le 21 décembre à 02 h UTC. Airflow remis à son état initial arrêté, donc aucune exécution planifiée tant qu’il reste arrêté. Aucun nouveau DAG d’entraînement déclenché.

### Incident hors fenêtre de répétition

Après la fin des 30 minutes, l’horloge murale a présenté un écart d’environ deux heures et demie par rapport au temps d’exécution des processus. La session d’outils a été réinitialisée, sans réinitialisation de Docker. Pas de diagnostic certain de la cause. Le temps pytest de 9 831,68 secondes et la durée Gold de 9 286,9 secondes incluent cet intervalle et ne sont pas des benchmarks. Des erreurs Spark RPC CoarseGrainedScheduler ont été consignées. Le traitement du lot 176 a finalement réussi. Le lot 177 a traité 431 événements avec quatre versions intermédiaires et zéro rejet. La position Kafka a atteint 15 979 avec un écart nul au contrôle ultérieur. La sonde de santé positive après la reprise coïncidait avec un nouveau calcul du KPI global, elle ne prouve pas à elle seule le rattrapage de tous les changements.

**Contrôle d’intégrité final** · scripts/check_integrity.py, une seule JVM de contrôle à un cœur, 900 Mio, code retour 0. Les 26 lignes de contrôle sont positives. Lots 0 à 179 sans trou, sept rejeux historiques. Aucun doublon ou trou inexpliqué sur les neuf couples sujet/partition dans Bronze. Silver contient 100 318 tickets, 369 528 événements et 37 892 avis sans clé dupliquée. Pour les lignes source suffisamment anciennes, aucune absence sans motif et zéro divergence d’état sur 3 155 tickets comparables. La fenêtre de tolérance est de dix minutes, les tombstones sont pris en compte séparément. Il ne s’agit pas d’une garantie universelle d’absence de perte.

## 7. Verdict indépendant

**16/20 technique, estimation personnelle**. Pondération sur cinq blocs, sans pénalité pour les supports académiques non évalués.

|Bloc|Points|Justification|
|---|---:|---|
|Ingestion, architecture, qualité et analytique|4,5/5|Deux parcours et réconciliation observés, tests d’intégrité convaincants, parallélisme local|
|ML et validité scientifique|4/5|Comparaison à seuil égal, calibration et capacité. Coûts et impact encore hypothétiques|
|Exploitation et fiabilité|2,5/4|Reprise vérifiée, renouvellements et latence irrégulière. Horloges à contrôler|
|Restitution et utilité|2,5/3|Trois parcours et simulation explicite. Passage à l’action externe|
|Tests, reproduction et gouvernance|2,5/3|96 succès, base isolée. Clone vierge et effacement complet non validés|

Le projet est présentable comme plateforme décisionnelle expérimentale, en annonçant le quasi-temps réel et le mode local. Pour la soutenance, garder une fiche déjà publiée en secours et prévoir plusieurs minutes de marge pour le direct. Ne pas lancer entraînement ou tests lourds pendant la démonstration. Présenter l’historique Airflow si le service est arrêté. Montrer le coût à seuil égal avant de comparer les politiques. Le meilleur argument est la mesure du chemin complet et de ses limites.

Les points à défendre restent le besoin de distribution, la fidélité Bronze, le périmètre du DAG, les limites d’effacement, la rétention JVM, la différence d’horloge et le manque de validation terrain. Aucun changement de modèle ou de seuil opérationnel ne se justifie sur les seules données déjà consultées. Les livrables académiques restent distincts de ce verdict.
