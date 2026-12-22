# ResolveIQ | Audit indépendant de soutenance
> **Mise à jour après réception du PDF officiel.** La [matrice officielle et les résultats des corrections](VALIDATION_TECHNIQUE.md) remplacent la section 4 et le bilan provisoire pour l’état actuel. Le texte qui suit conserve les constats du premier audit, avant corrections.

20 décembre 2026 · dépôt local caef58e · EMSI, IA et Data Management

## 1. Résumé exécutif

**Avis favorable pour une répétition, défavorable pour un dépôt définitif en l’état.** La meilleure preuve de valeur tient en une minute. Ouvrir une file de 748 tickets, isoler les 98 urgences, expliquer pourquoi un ticket passé de 46 % à près de 100 % exige une affectation. Montrer ensuite où s’arrête la preuve. Aucun conseiller réel n’a évité un retard dans cette expérience.

Trois risques dominent. Le cahier officiel manque au périmètre reçu et les contributions sont vierges. Le choix du seuil détériore le coût défini dans le projet malgré une meilleure précision. La marge mémoire est faible et le service Airflow est arrêté. Les trois peuvent être abordés sans ajouter de technologie.

**Périmètre.** Inspection ciblée du code, des scripts, de Git, des documents et résultats, interrogation SQL, Chrome et tests isolés. Lecture non exhaustive des fichiers. Aucun accès au PFA. Pas de changement de source, modèle, branche ou configuration métier. L’activité synthétique déjà lancée continue de changer les compteurs. Les mesures ci-dessous sont des instantanés. Les résultats historiques indiqués comme tels ne valent pas reproduction.

## 2. Présentation simple

Une responsable doit choisir qui aider avant que le temps promis au client ne soit écoulé. Le responsable de centre de contacts, la direction des opérations ou un prestataire de support pourraient acheter cette aide pour diminuer escalades, insatisfaction et éventuelles pénalités contractuelles. Le produit observe, classe, explique et permet de comparer des politiques. L’affectation effective reste dans l’outil de support.

La contribution principale est la combinaison d’un historique reconstruit, d’une estimation à l’ouverture et d’un classement révisé avec le temps et la prise en charge. Le flux évite d’attendre le lendemain. Le ML estime un risque conditionnel quand la seule échéance ne départage pas les cas. Power BI pourrait restituer ces indicateurs et intégrer des scores externes. La difficulté est en amont, dans la reconstruction des états, la publication et la validation temporelle.

À ce débit, PostgreSQL, un traitement périodique et une interface légère seraient crédibles. Le Big Data se justifie ici par l’apprentissage des mécanismes de rejeu, l’hétérogénéité des événements et l’expérimentation à plus grande échelle. Aucune saturation de PostgreSQL démontrée. Streamlit double une partie de React mais fournit un secours. Grafana et Supervision se recouvrent pour le jury. Réserver Grafana à l’exploitation. Le ROLLUP et la comparaison de nombreux modèles ont surtout une valeur pédagogique tant qu’aucune décision supplémentaire n’est démontrée.

## 3. Utilisateurs et rôles

Chrome a présenté les menus suivants après connexion normale de chaque profil dans l’instance isolée. Les tests API sélectionnés incluent les permissions de routes. Socle commun = Vue d’ensemble, Alertes, fiche, Prévision, Modèles et Qualité.

|Rôle et métier|Pages supplémentaires et actions|Interdictions principales|Utilité|
|---|---|---|---|
|responsable, chef de plateau|Analyse, Risques, Simulateur, Équipes, Satisfaction. Filtrer et arbitrer|Comptes, Supervision|Répartir le travail|
|analyste, Data Analyst|Analyse, Risques, Simulateur, Satisfaction, Supervision|Équipes, Comptes|Étudier charge, dérive et fiabilité|
|admin, exploitation|Supervision, Comptes. Créer, désactiver et changer les droits selon le code|Analyse, Risques, Simulateur, Équipes, Satisfaction|Administrer et diagnostiquer|

Base resolveiq interrogée en agrégat, un compte actif et un inactif par rôle. Pas d’inscription publique. Le premier accès initialise les tables et les comptes de démonstration configurés. Ensuite l’administrateur crée les comptes via Comptes. Ce choix convient à un outil interne dont l’entreprise contrôle les accès. Le client final n’a rien à y faire. Le conseiller aurait besoin d’une vue limitée à ses affectations si l’on étendait le périmètre. Aucun rôle actuel ne garantit ce cloisonnement. L’admin conserve l’accès aux fiches via pilotage, à justifier.

Voir api/auth.py, api/main.py, frontend/src/App.tsx et components/Shell.tsx. Cookie HttpOnly, SameSite strict, durée 8 h, empreinte en base, vérification de session et du compte actif, contrôle serveur par permission. Suppression de session à la sortie, révocation lors d’un changement de rôle ou d’activité. Déconnexion HTTP 204 observée pour les trois rôles. Désactivation, modification de mot de passe et expiration non rejouées. Aucun essai offensif.

## 4. Traçabilité et conformité

**Impossible de certifier le CDC.** L’unique pièce jointe est la demande d’audit. Aucun PDF dans le projet, aucun sujet officiel identifié dans les fichiers suivis. docs/CONFORMITE.md est une autoévaluation. Les intitulés ci-dessous proviennent des points demandés pour cet audit. Pour chacune des lignes, page, citation officielle et caractère obligatoire ou optionnel restent inconnus. Les transformer en obligations fausserait le résultat.

✅ preuve directe sur le critère limité indiqué, 🟡 preuve partielle ou code seul, 🔴 manque constaté dans le périmètre, ⚪ non vérifiable, 🔵 réservé à une option officielle identifiée. Aucun symbole ne vaut certification du professeur.

|Point attendu|Constat, fichier et preuve|Test ou démonstration|Limite et suite|
|---|---|---|---|
|✅ Sources et génération|data_generator/generate_history.py et live_activity.py, historique et activité simulés|Tests de graine, dates et colonnes, montrer les événements|Valider sur un autre domaine|
|🟡 Volume, variété, vélocité|config/platform.yml, tickets, événements et avis, 100 263 faits|KPI et lots SQL|Archiver les traces du million|
|🟡 Batch|spark/jobs/bronze_batch.py et silver_batch.py, historique réconcilié|Montrer les 97 219 lignes batch seules|Rejouer sur installation vide|
|✅ CDC et Kafka actifs|ingestion/register_connector.py, pgoutput, connecteur et tâche RUNNING|Statut Connect et progression des offsets|Tracer une mutation précise lors de la répétition|
|✅ Structured Streaming actif|spark/jobs/stream.py, lots 145 à 148|Comparer les heures de fin|Mesurer aussi la visibilité écran|
|🟡 Lambda|spark/gold.py et serving.reconciliation, voies réunies|Sommer les trois origines|Tester les conflits de même date|
|🟡 Distribution|spark/common.py, Spark local, services conteneurisés|Montrer master et Compose|Aucun cluster multi-hôte établi|
|🟡 Delta et médaillon|spark/silver.py, spark/jobs/stream.py, écritures Delta et MERGE|Montrer les tables du catalogue|Historique transactionnel non relu intégralement|
|🟡 Nettoyage et qualité|quality/rules.py, validate.py, six rapports HTML batch/flux, écran Qualité|Comparer reçus et retenus|Réconcilier les motifs et doublons|
|✅ Analyse SQL publiée|spark/gold.py, faits, dimensions, CUBE et ROLLUP|Tests de totaux et écran Analyse|Ne jamais sommer plusieurs niveaux|
|✅ Scores et évaluation enregistrés|ml/train.py, holdout.py, version 4, matrice MLflow|Recalcul section 7|Pas de réentraînement ni de validation externe|
|🟡 Orchestration|airflow/dags/supportai_pipeline.py, dernier run 14/14|Historique SQL|Service arrêté, vérifier prochaine planification|
|✅ Traçabilité MLflow|ml/promote.py, alias et artefact retrouvés|Comparer version aux tickets|Conserver empreinte du modèle|
|✅ Visualisation principale|frontend/src/pages, api/main.py, données Chrome et SQL|Parcours section 5|Interactions partielles|
|🟡 Supervision et secours|grafana/, dashboards/app.py, sondes positives|Afficher santé et Supervision|Panneaux et secours non validés visuellement|
|🟡 Gouvernance et protection|governance/RGPD.md, catalogue 51 entrées, pseudonymisation Silver|Montrer Qualité|Effacement et rétention non exercés|
|🟡 Permissions|api/auth.py, tests de routes et menus|Comparer trois profils|Cycle complet à tester hors production|
|🟡 Documentation et reprise|README.md, scripts/, .env.example|Build local réussi|Clone vierge non essayé|
|⚪ Dépôt distant et structure imposée|Git local, 15 commits sous un auteur|Présenter historique local|Publication et consigne à confirmer|
|🔴 Contributions renseignées|docs/CONTRIBUTIONS.md vide|Ouvrir la fiche|Documenter les travaux réels|
|⚪ Rapport et diapositives|Non identifiés ici, formats évoqués dans docs/CONFORMITE.md|Contrôler les livrables séparés|Vérifier longueurs sur original|
|🟡 Démonstration|docs/SCENARIO_JURY.md prévoit 12 à 14 min|Parcours vérifié par segments|Répéter 30 min sans interruption|

Total obligatoire, satisfaites, partielles, absentes, non vérifiées et pourcentage strict **indéterminables**. La formule à appliquer est le nombre d’obligations intégralement prouvées divisé par le nombre d’obligations du document original. Les risques de points concernent surtout la preuve individuelle, les livrables, la portée du mot distribué et le direct.

## 5. Audit fonctionnel écran par écran

Chrome réel sans interface graphique. Connexion chargée sur 18600. Parcours authentifiés sur le port temporaire 18609, même image, comptes de démonstration recréés dans des tables PostgreSQL temporaires, données analytiques du projet en lecture seule. Durées indicatives de navigation jusqu’au calme réseau incluant son attente, une mesure par page sauf indication. Le rendu textuel, les requêtes et certains contrôles ont été examinés. Aucune conclusion exhaustive sur les boutons.

|Écran|Mesure et constat direct|Limite ou recommandation|
|---|---|---|
|Connexion|Formulaire visible, trois connexions réussies en isolation|Tester clavier et expiration prolongée|
|Vue d’ensemble|1,65 s, 432 à traiter dont 98 immédiats|Distinguer heure de lecture et heure Gold|
|Alertes|0,99 s, 25 lignes, page 2, filtre Immédiat conservé après recharge, recherche inexistante et état vide|Deux erreurs isolées décrites section 10, contrôler les requêtes simultanées|
|Fiche|Ouverture depuis une ligne et fermeture Échap, dates et facteur explicatif lus|Mettre la raison du risque actuel au même niveau que l’initial|
|Analyse|1,34 s, historique et mois disponibles|Contrôle SQL via tests, chaque mois non parcouru|
|Prévision|1,11 s, 2 113 attendus, somme SQL concordante|Afficher dates exactes dès le titre|
|Risques|1,05 s, 698 éligibles et environ 387 retards attendus|Expliquer les 30 déjà répondus|
|Simulateur|1,40 s, flèche clavier de 48 à 49 %, contenu modifié|Exposer le coût à politique constante|
|Équipes|1,08 s, 23 conseillers sur 40 signalés en écart|Écart individuel et saturation d’équipe sont distincts|
|Satisfaction|1,24 s, 65 % parmi les répondants|Garder le taux de participation visible|
|Modèles|0,93 s, version 4, ouverture Dérive, 5 variables sur 9 décalées|Identifier période et générateur à côté des métriques|
|Qualité|1,04 s, 97,6 % utilisables|Afficher les lignes sans les confondre avec des tickets|
|Supervision|5,12 s analyste puis 1,01 s admin|Prévoir un délai pour les sondes, signaler l’arrêt volontaire|
|Comptes|0,99 s admin, texte de gestion présent|Aucune écriture durable testée|

## 6. Architecture Big Data

1. Le générateur produit 540 jours configurés, graine 42, des arrivées, affectations, changements et avis. Le batch lit l’historique généré. seed_source.py et live_activity.py alimentent la source opérationnelle PostgreSQL support_ops. Le batch n’a pas besoin de faire transiter chaque ligne par Kafka.
2. Le WAL logique est décodé via pgoutput. Debezium Connect émet les changements dans Kafka, trois partitions par défaut à la création selon ingestion/register_connector.py. Trois sujets observés dans le heartbeat, nombre physique de partitions non recompté. Kafka sépare cadence des écritures et consommation, permet une reprise dans la limite de rétention.
3. Structured Streaming, startingOffsets earliest au premier départ, maximum 20 000 offsets par déclenchement, foreachBatch et checkpoint cdc. Bronze conserve le message, la partition et l’offset. txnAppId et txnVersion protègent la réécriture du même micro-lot. Le checkpoint et l’identité de transaction doivent rester cohérents.
4. Silver type les dates et identifiants, contrôle les règles, sépare les invalides avec motifs, réduit les champs et pseudonymise. Contrôles Great Expectations et rapports de qualité à distinguer des expressions SQL qui isolent les rejets. Par identifiant, la fenêtre retient la version la plus récente, puis l’ingestion départage localement. MERGE exige une date strictement supérieure pour mettre à jour. Une correction tardive plus ancienne ne remplace donc pas l’état récent. Deux valeurs différentes au même timestamp entre lots constituent un cas limite. Tester aussi suppression suivie d’un rejeu ancien. Aucun watermark ne garantit à lui seul l’ordre métier.
5. Gold reconstruit les événements, priorité initiale, première résolution, fait ticket et dimensions dont temps et priorité. CUBE mois × catégorie × priorité avec grouping_id, ROLLUP temporel. Le compteur de créations, celui des premières résolutions et celui des échéances portent sur des dates différentes. Dates locales Africa/Casablanca pour le métier, horodatages techniques UTC. Vérifier le changement d’heure et les timestamps sans zone.
6. Le calcul ML publie les scores et les résultats dans les tables de service PostgreSQL analytics. L’API FastAPI interroge serving et monitoring, api/queue.py recalcule le risque actuel à l’heure UTC. React Query relit les données et peut conserver temporairement la réponse précédente. Les graphiques ECharts ne lisent pas directement Delta. La réplication des résultats vers PostgreSQL facilite les interactions mais crée un délai supplémentaire.
7. Airflow orchestre les tâches batch à 02 h selon le DAG, sans rattrapage automatique des dates manquées, un run actif maximum. MLflow conserve paramètres, runs, artefacts et alias. Grafana exploite la télémétrie, la sonde de santé seule ne valide pas les requêtes des panneaux.

**Contrôles.** 97 219 batch + 1 981 mixtes + 1 063 uniquement flux = 100 263, cohérent avec kpi_global. Un autre relevé donne 747 identifiants distincts sur 747 ouverts. Le flux a évolué entre les lectures. 519 982 lignes reçues, 507 350 utilisables, 1 164 et 11 468 dans les deux autres colonnes de data_quality, soit 97,57 % retenues. Les lignes comprennent plusieurs types d’entités. Le README annonce 5 047 642 lignes Bronze pour un million de tickets en 12,8 minutes. Aucun essai lourd reproduit ni preuve indépendante suffisante de ce volume historique. Spark local avec quatre cœurs par défaut et huit partitions de shuffle, un broker Compose. Architecture de services distincts, parallélisme local, aucune haute disponibilité démontrée.

**Temps et stabilité.** Sur 30 minutes enregistrées, 12 lots, 84 événements, retard moyen 50,61 s, extrêmes 15,71 et 122,74 s. Le code soustrait le maximum event_ts à l’heure de mesure avant rafraîchissement Gold. Il sous-estime donc potentiellement l’attente du plus ancien ticket et ne mesure pas le navigateur. Le champ backlog de ces lots ne doit pas être interprété spontanément comme un retard Kafka. Position observée 15 363 sur 15 363 à l’instant de la sonde. Le délai complet de 2 min 32 et le contrôle de 27 invariants viennent de docs/evolution/02_resultats_experimentaux.md. Aucun nouveau ticket injecté et aucune garantie de zéro perte.

Le document décrit une rétention de plans et snapshots Delta, environ 25 Mo par passage et des erreurs Java heap space. Sans profilage du tas, attribution exacte non confirmée. MemoryGuard vérifie aussi le début de lot, limites par défaut 55 % du tas ou 88 % du conteneur selon sa mesure anonyme. Sortie volontaire 75 et relance du processus, reprise par checkpoint. Des renouvellements réussis figurent dans job_runs. **Rétention contenue, disparition non prouvée.** Le compteur de redémarrages Docker peut rester à zéro pendant ces renouvellements internes. Aucun arrêt provoqué. La fenêtre historique rassure pour 20 à 30 minutes, sans garantie sous charge supplémentaire. Éviter le cumul navigateur, batch et Airflow sur cette machine.

## 7. Audit scientifique

**Cible.** spark/gold.py fixe l’échéance à la création plus 8 h en Élevée, 24 h en Normale, 48 h en Basse selon la priorité initiale. Première réponse marquée résolue après cette échéance = 1, exactement à l’échéance = 0. Sans réponse lorsque le délai expire = 1, avant échéance résultat inconnu. Une réouverture ne réinitialise pas cette première résolution. Ce choix doit être explicité face à un contrat qui mesurerait la clôture définitive.

**Apprentissage.** ml/features.py indexe catégorie, priorité et canal avec gestion des inconnus, encode heure et jour, normalise les numériques. Indicateur de description absente, longueur logarithmique, week-end, stock, arrivées et charge nette sur 24 h, dépassements récents, consommation du délai et interactions avec la priorité. Aucun texte libre nécessaire. Le traitement des inconnus catégoriels ne garantit pas l’imputation de tout numérique. Contrôler l’absence de valeurs nulles avant assemblage.

ml/train.py filtre les labels définitifs et impose une échéance atteinte à la coupure d’apprentissage. Trois validations progressives configurées aux fractions 20–33, 45–60 et 70–85 %, puis apprentissage de développement et test final à partir de 85 %. 83 831 en apprentissage publié, 41 895 observations de validation cumulées, 14 897 en test. Ces trois tailles ne s’additionnent pas. Prévalence en apprentissage 23,2 %, validation 29,4 %, test 46,8 %, réserve 48,1 %. La réserve ml/holdout.py utilise la graine 20271, même générateur et période de référence. Elle teste une autre réalisation du simulateur. La reconstruction rétrospective des historiques doit être comparée aux données réellement visibles à l’arrivée, surtout en présence de retards. Aucun test de fuite exhaustif rejoué.

Paramètres configurés dans config/platform.yml, logistique régularisation 0,001, elasticNet 0, 80 itérations maximum, forêt 60 arbres profondeur 9, boosting 40 itérations profondeur 4 pas 0,1. Comparaisons avec règle et majorité. PR-AUC de validation privilégiée, marge d’explicabilité 0,005. Seuil selon objectif de précision 70 %, atteint à 70,34 % en validation et légèrement manqué sur réserve. MLflow champion 4, candidat 6, les 748 ouverts observés portent la version 4, également affichée dans Modèles. Concordance des métadonnées sans comparaison binaire des poids.

|Jeu et version|Seuil|Accuracy|Précision|Rappel|F1|ROC-AUC|PR-AUC|Brier|ECE|
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|Test v4|0,48|72,53 %|68,13 %|77,65 %|0,726|0,809|0,785|0,180|0,0369|
|Réserve v2|0,25|64,56 %|58,05 %|94,98 %|0,721|0,810|0,793|0,179|0,0344|
|Réserve v4|0,48|73,28 %|69,56 %|79,09 %|0,740|0,821|0,805|0,174|0,0312|

Sources croisées serving.ml_evaluation, MLflow latest_metrics et evaluation_reservee.json. AUC lues, non recalculées depuis les scores individuels. Sur 15 224 observations, matrice v4 VP 5 794, FP 2 536, FN 1 532, VN 5 362. Recalculs (5 794 + 5 362)/15 224, 5 794/8 330, 5 794/7 326 et moyenne harmonique confirment les annonces. La classe majoritaire seule donne 51,88 % d’accuracy et zéro rappel positif. Une sélection aléatoire aurait une précision attendue proche de 48,12 %.

**Le piège du seuil.** V2 donne respectivement 6 958, 5 028, 368 et 2 870. V4 retire 2 492 faux positifs et ajoute 1 164 faux négatifs. Avec FP + 3 × FN, v2 coûte 6 132 unités, v4 7 132, soit +16,3 %. À coûts constants et sans plafond de capacité, la bascule se produit à un rapport FN/FP de 2,14. Les deux versions diffèrent aussi par leurs variables. Comparer v4 à plusieurs seuils sur validation à capacité identique avant toute décision. Le gain de ROC-AUC de 0,011 ne démontre pas une supériorité statistique. Intervalles de confiance par blocs temporels souhaitables.

**Priorisation.** Dans serving.ml_priorisation, réserve, une place par heure et 682 interventions, la simulation compte 376 succès avec la priorité, 569 en FIFO, 602 à l’échéance ou au risque initial et 666 avec le risque actualisé. Soit +97 sur FIFO. Les 97,65 % de succès simulés couvrent seulement 666/7 326 = 9,09 % des dépassements. Le rejeu suppose une action assez précoce et efficace, délai minimal configuré d’une heure. Aucun effet causal mesuré. Les probabilités actualisées utilisent le score initial, la fraction écoulée et la prise en charge. Ne pas attribuer automatiquement au score actualisé la calibration mesurée pour le score initial.

**Dérive et simulation.** ml/drift.py et l’onglet Dérive distinguent entrées, prédictions et performances sur labels disponibles. Seuils PSI 0,10 et 0,25, minimum 200, surveillance de l’AUC et de la calibration. Cinq variables décalées sur neuf appellent une analyse par période et priorité. L’ECE globale de 3,12 points ne garantit pas les probabilités extrêmes. Le simulateur compare des politiques avec des matrices historiques, capacité et coûts. Le test API vérifie l’absence de changement des résultats publiés. Aucune intervention individuelle réelle. Les dépendances charge, heure et délai viennent largement de generate_history.py. Résultats défendables comme expérience synthétique, aucune preuve d’efficacité commerciale.

**Prévision.** ml/forecast.py choisit par horizon sur validation. WAPE agrégé de réserve issu de serving.prevision_evaluation, erreur absolue totale rapportée au volume.

|Méthode|Jour|Heure|
|---|---:|---:|
|Semaine précédente|19,76 %|36,98 %|
|Moyenne quatre semaines et sélection observée|18,35 %|30,59 %|
|Poisson|17,23 %|28,75 %|
|Boosting|19,82 %|29,76 %|

La sélection améliore la référence hebdomadaire. Poisson fait mieux sur cette réserve, avec des valeurs différentes des 16,9 % et 28,6 % du document d’évolution. Identifier le run au lieu de choisir après examen du test. La moyenne retenue reste justifiable. Couverture journalière de test observée 82,46 % pour une cible de 80 %. L’incertitude horaire reste élevée.

## 8. Cinq décisions métier

1. Début de journée. 20 hors délai + 98 immédiats + 334 élevés + 175 à surveiller + 121 normaux = 748. Les 432 sont les deux catégories d’action avant échéance. Les 698 sans réponse encore à temps s’obtiennent en retirant 20 expirés et 30 déjà répondus. Les quelque 387 retards attendus sont une espérance. Affecter les urgences sans conseiller, puis revoir les échéances. L’écart affiché pour 23 conseillers ne désigne pas une équipe réellement disponible.
2. Ticket synthétique 1000001721, livraison web normale, créé le 19 à 19 h 15, échéance le 20 à 19 h 15. Au contrôle, 2 h 56 restantes, sans prise en charge, score initial 46 %, actuel affiché 100 %. La charge à la création est citée. Affecter immédiatement dans le système métier. Aucun délai gagné garanti.
3. Prévision du 20 au 26 décembre, somme 2 112,75 arrondie à 2 113. Pointe publiée de 106 le 26 à 19 h, heure de table à confirmer en local. La fenêtre inclut le jour courant. Elle ne donne pas la semaine civile suivante complète. Prévoir du renfort flexible, pas un effectif précis sans durée moyenne de traitement et disponibilité.
4. Analyste. Comparer validation, test et réserve, puis les cinq variables en dérive. Vérifier si la prévalence a changé avant d’attribuer la baisse au modèle. Aucune promotion automatique à recommander.
5. Exploitation. Croiser sonde Connect, offsets, fin de lot, dernière publication Gold et horodatage écran. Un connecteur vert ne garantit pas un modèle frais. Si Airflow est arrêté, préserver la consultation et expliquer la dernière exécution.

## 9. Expérience utilisateur

Produit crédible de fin d’études grâce aux verbes d’action, aux échéances, à la fiche explicative et au simulateur. L’identité ResolveIQ est cohérente, quoique le suffixe IQ soit générique. Les libellés français sont concrets. La navigation sombre, les accents menthe, les panneaux de chiffres et les icônes standard sont familiers. Le caractère distinctif vient du contenu de la file. Aucune refonte globale justifiée. Appréciation visuelle limitée au DOM et aux styles, sans captures conservées ni revue pixel par pixel.

|Écran|Risque d’usage|Ajustement ciblé|
|---|---|---|
|Connexion et navigation|Marque seule peu explicite pour un nouvel utilisateur|Garder le sous-titre métier lisible et montrer le rôle actif|
|Vue et Risques|Plusieurs définitions de « risque »|Afficher les dénominateurs et le passage 748 → 698|
|Alertes et fiche|Table large, urgence et action éloignées sur mobile|Prioriser numéro, délai et action. Signaler le défilement|
|Modèles et Qualité|Densité et acronymes|Commencer par la décision puis déplier la métrique|
|Équipes|Écart interprété comme sanction|Rappeler taille d’échantillon et composition des dossiers|
|Prévision|Marge et dates moins visibles que le total|Mettre l’origine près du titre|
|Supervision|Attente initiale de cinq secondes|Indiquer la sonde en cours|

Tests Chrome sur Alertes uniquement, largeur du document et lignes DOM après redimensionnement.

|Résolution|Largeur mesurée|Lignes|
|---|---:|---:|
|1920 × 1080|1920|25|
|1440 × 900|1440|25|
|1366 × 768|1366|25|
|1280 × 720|1280|25|
|768 × 1024|768|25|
|375 × 812|375|25|

Pas de dépassement horizontal global mesuré. Le tableau a son propre défilement. Cela ne prouve ni la visibilité de toutes les colonnes ni la facilité tactile. Boutons nommés, région de tableau focalisable, Échap et curseur clavier observés ou identifiés dans le code. Contraste, lecteur d’écran, animations, zoom, graphiques et erreurs de console non contrôlés exhaustivement.

## 10. Résultats réels des tests et reproductibilité

|Contrôle|Résultat indépendant|Portée|
|---|---|---|
|pytest ciblé dans jobs|56 réussis, 7 désélectionnés, 16 avertissements|test_api, test_decision, test_generator et test_forecast, sélection ci-dessous|
|pytest test_stream.py|4 réussis|Garde mémoire simulée, pas de JVM sous charge|
|Vitest app.test.tsx|10 réussis sur 11, deux passages avec un échec chacun|Au second, « la vue d’ensemble montre la situation et la file prioritaire », élément « 1 immédiat » introuvable|
|TypeScript et Vite|tsc --noEmit atteint puis Vite produit les assets en 5,05 s lors du build direct|Sortie temporaire. Première invocation npm mal transmise par PowerShell, erreur de commande de l’audit|
|Chrome|12 routes après connexion, fiche et dérive en plus|Vérifications détaillées sections 5 et 9|
|Spark, qualité, ML|Suites complètes non exécutées|Mémoire insuffisante pour les lancer prudemment en parallèle du flux, test_ml contient un ajustement landmark.fit exclu|
|Airflow|Dernier run success le 20 à 12:53 UTC, 14 tâches réussies, précédent failed à 12:18|Conteneur arrêté, code 143, cause exacte non établie|
|MLflow, Grafana, Streamlit|Health OK, base Grafana ok, secours ok|Pas de validation intégrale de leurs interfaces|

**70 succès distincts et un échec sur les 71 tests retenus.** Ne pas annoncer 90 réussites. Aucun cumul des répétitions. Premier appel API sans variables de démo ignoré puis remplacé par le passage configuré. Désélections pytest par noms partiels account_life, guessing, database_role, tokens, another_site, forecast_inputs et last_origin. Les premiers touchent les comptes, la sécurité ou une tentative d’écriture, les deux derniers exigent Spark. Tests d’API sur les comptes temporaires et requêtes comparatives en lecture seule. La série vérifie pagination sans doublon, totaux SQL, filtres, agrégats, fiche, simulateur, routes, risques et cohérence des équipes. Les mocks React ne valident pas le réseau réel. Le test Vue attend un texte chargé de façon asynchrone, délai configuré 5 s. Cause exacte à isoler. La présence des 98 immédiats en réel empêche de conclure à une panne générale.

**Isolation.** Le service existant était déjà actif. Instance éphémère de la même image lancée sans dépendances, search_path PostgreSQL limité à pg_temp pour les tables de comptes. Le pool ouvre plusieurs connexions. Lors d’un passage Chrome complémentaire, deux réponses 500 sur /api/tickets, avec UndefinedTable sessions dans les journaux de cette instance. Une table temporaire est propre à sa connexion. Cette isolation explique les erreurs observées et ne permet pas de les attribuer au déploiement courant. Instance d’audit arrêtée. Aucun événement pageerror remonté sur les parcours instrumentés. Pas de collecte intégrale des avertissements console.

**Machine.** E disponible, 295,80 puis 295,74 Gio libres, C 43,08 puis 42,81. Mémoire disponible de 2,42 à environ 1,01 Gio, puis 2,04. Spark streaming observé à 101 puis 163 % CPU Docker, 1,04 puis 2,09 Gio sur 2,25. Pas de message ERROR ou OutOfMemory trouvé sur 30 minutes de journaux streaming et resolveiq au contrôle. Zéro redémarrage Docker observé pour ces deux conteneurs. Le refus initial du tube Docker provenait du confinement de commande. Accès normal hors sandbox. Montage projet /app en lecture seule, lakehouse nommé sur /data, pgdata pour PostgreSQL, kafka pour le broker. Localisation physique du disque virtuel Docker sur E non confirmée.

**Images et accès locaux.** PostgreSQL 17 sur 55432, Kafka 3.9.0 interne 9092, Connect 3.1.3.Final sur 18083, Grafana 11.4.0 sur 13000, image platform:local pour MLflow 15000, Streamlit 18501, activité, streaming et Airflow. ResolveIQ 18600, image resolveiq:local e62e92aa90e8. Même SHA-256 pour api/main.py local et embarqué, même nom index-Dejr1482.js généré et embarqué. Contrôle partiel, les autres fichiers ne sont pas certifiés identiques.

**Clone.** README prévoit 16 Go dont 8 pour Docker et 15 Go de disque. .env.example, scripts/init-env.ps1, Dockerfile, Dockerfile.web, dépendances Python, package-lock et générateur présents. Préparer l’environnement, construire les images, exécuter pipeline.ps1 -Profil dev, puis start.ps1, enfin stop.ps1. Les volumes et modèles locaux ne suivent pas Git. Un clone doit constituer ses propres résultats. Ne pas compter sur la version 4 comme identifiant universel. Les chemins /app et /data sont internes aux conteneurs. Aucun besoin établi d’un E identique sur une autre machine. Installation propre non tentée car elle implique génération, entraînement et nouvelles ressources. Le README demande d’arrêter le flux avant les tests complets sur 16 Go, incompatible avec la préservation des services. Les scripts de remise à zéro n’ont pas été lancés.

## 11. Problèmes et preuves à conserver

- **Écart de définition.** « Calculé à » peut provenir de dataUpdatedAt côté client, par exemple dans Forecast.tsx. Une lecture fraîche peut servir une ancienne prévision. Contrôler séparément origine, publication et lecture.
- **Écart scientifique.** L’artefact de réserve et la table ml_evaluation concordent. Le chiffre de 73,3 % décrit la réserve. Le test ordinaire donne 72,5 %. Les matrices ml_confusion de test ne doivent pas être présentées comme celles de la réserve.
- **Écart entre décision et prévision.** 100 % affiché sur la fiche observée peut résulter d’un arrondi. Une probabilité très élevée ne garantit pas le résultat. L’explication à la création ne suffit pas à expliquer toute l’évolution.
- **Écart opérationnel.** Une ligne de monitoring récente ne valide pas chaque couche. Les lots peuvent précéder Gold. Le renouvellement automatique compense une pression mémoire persistante.
- **Écart de preuve académique.** L’historique local sous un seul auteur ne permet ni de confirmer ni de nier le travail collectif. Le tableau individuel reste à remplir sur pièces.

Requêtes de vérification en lecture seule, dans analytics sauf indication contraire.

~~~sql
SELECT * FROM serving.kpi_global;
SELECT model_version, count(*), count(DISTINCT ticket_id),
       count(first_resolved_at) FROM serving.tickets_ouverts GROUP BY 1;
SELECT * FROM serving.reconciliation;
SELECT * FROM serving.ml_evaluation WHERE jeu='réserve' OR retenu;
SELECT * FROM serving.ml_priorisation WHERE jeu='réserve' AND capacite_heure=1;
SELECT min(jour), max(jour), sum(prevu) FROM serving.prevision_jour;
SELECT count(*), sum(events), avg(lag_seconds), max(lag_seconds)
FROM monitoring.stream_batches WHERE finished_at > now() - interval '30 minutes';
-- Dans mlflow
SELECT * FROM registered_model_aliases;
-- Dans airflow
SELECT dag_id,state,end_date FROM dag_run ORDER BY id DESC LIMIT 2;
~~~

## 12. Plan d’amélioration priorisé

Estimations pour une personne connaissant le projet, hors attente du professeur. Les cinq premières lignes forment le plan avant soutenance. Aucune correction appliquée.

|Priorité|Preuve et conséquence|Correction et valeur|Difficulté, durée, régression|
|---|---|---|---|
|P0 dépôt|CDC indisponible, contributions vides, perte de points impossible à borner|Comparer l’original page par page, compléter les contributions avec preuves, vérifier rapport et support pour sécuriser le dépôt|Moyenne, 1 à 2 jours, faible|
|P0 direct|RAM proche de 1 Gio libre, Airflow arrêté|Répéter 30 min dans le profil prévu, garder les résultats du DAG, tester le mode Consultation et le secours pour éviter un blocage|Faible, 1 à 2 h, faible|
|P0 interprétation|Coût +1 000 unités et succès simulés|Présenter les deux matrices, rapport de coûts et capacité. Distinguer détection et prévention pour éviter une conclusion fausse|Faible, 2 h, faible|
|P1|Vitest 10/11, 90 non confirmés|Reproduire à froid, inspecter le rendu, stabiliser l’attente sans supprimer l’assertion, rejouer sur machine isolée pour fiabiliser le bilan|Moyenne, 3 à 6 h, faible|
|P1|Retard mesuré avant Gold, dates de prévision ambiguës|Afficher origine et publication, mesurer un identifiant jusqu’à Chrome pour prouver la fraîcheur|Moyenne, 4 à 8 h, moyen|
|P1|Chiffres Poisson différents du document et réserve réutilisée|Lier chaque tableau au run et à sa graine, figer un protocole futur pour rendre les comparaisons auditables|Faible, 2 à 4 h, faible|
|P1|MERGE strict, interruptions non reproduites|Tester horodatages égaux, suppression tardive et rejeu dans un lac isolé pour protéger la cohérence|Élevée, 1 à 2 jours, moyen|
|P2|30 réouverts ou déjà répondus difficiles à retrouver, 100 % ambigu|Exposer la décomposition des effectifs et un affichage des extrêmes adapté à la valeur brute|Faible, 3 à 5 h, faible|
|P2|Pression mémoire récurrente|Profiler les rétentions JVM et vérifier la taille des plans sur longue durée avant de modifier les limites|Élevée, 2 à 4 jours, moyen|
|P2|Admin voit les tickets et pas de cloisonnement par équipe|Revoir les permissions selon le futur client, tester la révocation et les journaux en environnement dédié|Moyenne, 2 à 4 jours, élevé|
|P3|Absence de résultat terrain|Pilote encadré sur données autorisées, évaluation prospective et mesure du coût réel avant commercialisation|Élevée, plusieurs semaines, élevé|

## 13. Questions du jury

|Question|Pourquoi|Réponse défendable|Preuve|À éviter|
|---|---|---|---|---|
|1. Pourquoi ce sujet ?|Valeur|Choisir les urgences avant expiration avec une capacité limitée|Alertes|Promettre zéro retard|
|2. Où est le Big Data ?|Échelle|Historique, événements CDC, transformations parallèles et rejeu|spark/common.py et stream.py|Assimiler le volume courant à un cluster|
|3. Pourquoi Kafka ?|Découplage|Tampon et offsets entre changements et consommation|stream.py|Garantir l’ordre global|
|4. Pourquoi Debezium ?|Source|Lecture des changements PostgreSQL via pgoutput|register_connector.py|Parler de polling SQL|
|5. Pourquoi Spark ?|Choix moteur|SQL, fenêtres, streaming et MLlib dans la même chaîne|spark/gold.py|Prétendre que SQL seul est impossible|
|6. Pourquoi Delta ?|Fiabilité|Écritures transactionnelles et MERGE des versions|spark/silver.py|Promettre une transaction globale jusqu’à React|
|7. Pourquoi Lambda ?|Architecture|Réunir la profondeur historique et les modifications récentes|reconciliation|Compter deux fois les mixtes|
|8. PostgreSQL seul ?|Sobriété|Plausible à ce débit, moins démonstratif pour le rejeu sur lac|kpi_global|Inventer un benchmark|
|9. Pourquoi pas Power BI seul ?|Différenciation|La valeur réside dans les scores et la file recalculée en amont|api/queue.py|Nier ses capacités de visualisation|
|10. Pourquoi synthétique ?|Validité|Contrôle du scénario et reproductibilité par graine|generate_history.py|Parler de clients réels|
|11. Quel volume ?|Honnêteté|100 263 faits au relevé, million historique annoncé|kpi_global, README|Additionner événements et tickets|
|12. Est-ce temps réel ?|Sémantique|Micro-lots en quasi-temps réel|stream.py|Dire instantané|
|13. Quelle latence ?|Mesure|50,61 s moyennes jusqu’à la mesure du lot sur la fenêtre examinée|stream_batches|Dire délai écran|
|14. Les doublons ?|Idempotence|Transaction Bronze puis version par identifiant et MERGE|silver.py|Oublier les timestamps égaux|
|15. Les invalides ?|Qualité|Règles, motifs et quarantaine avant Silver propre|quality/rules.py|Dire que tout est corrigé|
|16. Après interruption ?|Reprise|Checkpoint et rejeu sous réserve des offsets disponibles|stream.py|Garantir aucune perte sans test|
|17. La fuite est-elle corrigée ?|Stabilité|Le processus est renouvelé selon sa mémoire|MemoryGuard|Dire que la rétention a disparu|
|18. Quelle cible ?|Métier|Première résolution strictement après échéance ou délai expiré sans réponse|gold.py|Confondre clôture et résolution|
|19. Et si on change la priorité ?|Cohérence|L’échéance reste liée à la priorité initiale reconstruite|gold.py|Recalculer selon la dernière priorité|
|20. Pourquoi la logistique ?|Choix|Compromis PR-AUC et explicabilité dans la marge fixée|ml/train.py|La déclarer meilleure partout|
|21. Pourquoi PR-AUC ?|Classes|Elle lie précision et rappel, à lire avec la prévalence|ml/evaluation.py|La comparer sans taux de base|
|22. Pourquoi 0,48 ?|Décision|Cible de précision sur validation, 69,56 % sur réserve|config/platform.yml|Dire optimum économique|
|23. Comment éviter la fuite ?|Temporalité|Échéances connues à la coupure, variables historiques, validations glissantes|train.py et gold.py|Garantir toute absence de biais|
|24. Que signifie 0,821 ?|Statistiques|Capacité de classement ROC sur la réserve|ml_evaluation|Dire 82,1 % de bonnes réponses|
|25. Comment expliquer 46 % ?|Interprétation|Facteurs de la logistique à la création et charge antérieure|Fiche, ml/explain.py|En déduire une cause|
|26. Quel gain face à FIFO ?|Utilité|666 contre 569 succès simulés pour 682 actions|ml_priorisation|Présenter 97 clients sauvés|
|27. Prédire suffit-il ?|Causalité|Une décision dépend des coûts, des moyens et de l’efficacité de l’action|Simulateur|Confondre simulation et exécution|
|28. Quelle valeur ajoutée personnelle ?|Attribution|Expliquer les composants effectivement réalisés avec preuves individuelles|Git et CONTRIBUTIONS.md|S’attribuer le travail du groupe|
|29. Pourquoi la moyenne quatre semaines ?|Parcimonie|Choix sur validation, meilleure que semaine précédente, Poisson meilleur sur réserve|prevision_evaluation|Optimiser sur réserve|
|30. Peut-on vendre ?|Maturité|Prototype à valider prospectivement avec contrats et droits réels|Qualité et Comptes|Promettre un SLA de production|
|31. Comment industrialiser ?|Exploitation|Isoler les environnements, sécuriser les accès, tester restauration et charge, dimensionner selon mesures|Compose et monitoring|Déployer un cluster sans besoin|
|32. Quel modèle tourne ?|Traçabilité|Champion 4 et tickets version 4, candidat 6 distinct|MLflow et Modèles|Confondre dernier entraîné et servi|

## 14. Notation détaillée

Barème personnel faute de document officiel. La conformité reste non notée. Les seize autres dimensions ont le même poids, moyenne arithmétique. La préparation mesure les preuves disponibles et le scénario, jamais la performance orale future.

|Dimension|Sur 20|Motif|
|---|---:|---|
|Respect du CDC|NÉ|Original manquant|
|Architecture Big Data|16|Services intégrés, limite mono-hôte|
|Data Engineering|16|États et réconciliation, conflits à tester|
|Batch|15|DAG réussi, reprise vierge inconnue|
|Streaming|15|Actif, délais variables|
|Machine Learning|16|Comparaisons et explication|
|Qualité scientifique|14|Bonne temporalité, générateur commun et coût|
|Qualité des données|16|Quarantaine et indicateurs|
|Analyse décisionnelle|16|Cubes et action immédiate|
|Pertinence métier|16|Décision claire, impact non mesuré|
|Design et expérience|14|Parcours cohérent, appréciation visuelle partielle|
|Code|15|Séparation des modules, test rouge|
|Stabilité|13|Renouvellement, pression mémoire|
|Reproductibilité|13|Scripts présents, environnement neuf non prouvé|
|Documentation|14|Riche mais résultats à synchroniser|
|Potentiel professionnel|15|Bon prototype, validation terrain nécessaire|
|Préparation à la soutenance|12|Scénario présent, pièces et répétition à confirmer|

**Estimation provisoire 14,75/20**, 236 points sur 320 ramenés sur 20. Le noyau technique est plus convaincant que le dossier académique vérifiable. Aucune note officielle ou prédiction de note orale.

## 15. Verdict final

Oui, le travail est digne d’une cinquième année IA et Data Management. La chaîne Big Data est réelle, son déploiement reste local. Le problème métier est concret. La plupart des briques ont une fonction identifiable, avec une complexité supérieure au minimum nécessaire pour le débit observé. Le classement apporte une valeur simulée tangible, son impact en entreprise reste à tester. L’interface convient à une démonstration technique, sous réserve de la revue visuelle restante.

Le projet mérite une place dans un portfolio PFE avec la mention explicite « données synthétiques, Spark local, évaluation temporelle ». Une entreprise peut s’intéresser à un pilote. Pour une vente, il manque notamment des données représentatives autorisées, des SLA contractuels, l’intégration au processus d’affectation, une politique d’accès et de conservation validée, une restauration éprouvée et des objectifs de disponibilité mesurés.

**Ne pas soumettre définitivement aujourd’hui sans vérifier les pièces et répéter le direct.** Commencer par les cinq premières actions de la section 12. Pendant la soutenance, suivre un ticket, expliquer les trois populations, comparer FIFO et risque actualisé, puis exposer le compromis de coût. Reporter l’ajout de modèles, la refonte et l’infrastructure multi-hôte.
