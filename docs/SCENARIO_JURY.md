# Scénario de démonstration devant le jury

Durée : 12 à 14 minutes, plus les questions. Les chiffres bougent avec le flux : lire ceux de l'écran, pas ceux
de ce document. Seules les mesures du modèle sur l'historique réservé sont fixes.

**L'idée à faire passer** : la plateforme ne montre pas seulement ce qui s'est passé. Elle dit quel ticket
traiter maintenant, pourquoi, et ce que coûterait une autre règle d'alerte.

## Préparation (30 minutes avant)

1. Brancher le SSD `E:` et le secteur. Fermer navigateur, IDE et messagerie : Docker utilise presque toute la mémoire.
2. Démarrer sans Airflow, pour garder de la marge :

```powershell
powershell -ExecutionPolicy Bypass -File scripts\start.ps1 -SansAirflow
```

3. Ouvrir trois onglets : ResolveIQ (18600), Grafana (13000), MLflow (15000). Les mots de passe sont dans `.env` :
   `RESOLVEIQ_RESPONSABLE_PASSWORD`, `RESOLVEIQ_ADMIN_PASSWORD`, `GRAFANA_ADMIN_PASSWORD`. Se connecter **avant**
   l'arrivée du jury pour ne pas afficher `.env`.
4. Vérifier en bas à gauche « Flux actif », et dans Supervision (compte `admin`) que la chaîne temps réel fonctionne.
   Airflow y apparaît « Arrêté » : c'est normal ici.
5. Garder des captures de la dernière exécution complète d'Airflow, en secours.

## Déroulé

| # | Écran | À faire | À dire |
|---|---|---|---|
| 1 | Connexion, Vue d'ensemble | Entrer comme `responsable` | « Combien de tickets traiter avant leur échéance ? C'est le premier chiffre. Les données sont synthétiques. » |
| 2 | Vue d'ensemble | Montrer la barre des niveaux puis la courbe du respect du SLA | « La charge est au plus haut ; le respect du délai a baissé. » |
| 3 | Risques SLA | Cliquer sur la case la plus foncée | « Le tableau croise priorité et temps restant : il dit où agir. Le clic ouvre exactement ces tickets. » |
| 4 | Fiche ticket | Ouvrir le premier ticket, lire les deux risques | « Le risque à la création est la sortie du modèle. Le risque actuel tient compte du temps écoulé. L'urgence, elle, est une règle de gestion. » |
| 5 | Fiche ticket | Lire les facteurs, déplier « Vérifier le calcul » | « L'explication est exacte : la somme des contributions redonne le score du modèle. » |
| 6 | **Simulateur** | Lire la phrase du haut, puis mettre le seuil à 25 % | Voir « Le moment clé » |
| 7 | Simulateur, partie B | Faire défiler | « Ici l'issue est inconnue : ce sont des estimations, pas des résultats. » |
| 8 | Terminal | Lancer la création d'un ticket (commande ci-dessous) | « Je crée un vrai ticket dans la base source. » |
| 9 | Terminal | Commenter chaque étape qui s'affiche | « PostgreSQL, Debezium, Kafka, Spark, Bronze, Silver, Gold, puis la prédiction. Compter 2 à 3 minutes. » |
| 10 | Prévision, pendant l'attente | Montrer l'intervalle et le tableau des méthodes | « Une moyenne simple bat nos modèles en validation : nous l'avons gardée. » |
| 11 | Centre d'alertes | Chercher le numéro du ticket créé, ouvrir sa fiche | « Il est dans la file, avec son risque et son explication. » |
| 12 | Modèles, onglet Dérive | Montrer les variables en dérive | « Le classement tient encore, mais les pourcentages sont moins fiables. Nous le disons. » |
| 13 | Qualité des données | Montrer Great Expectations et la quarantaine | « Rien n'est jeté en silence : chaque ligne écartée a un motif. » |
| 14 | Supervision (compte `admin`), Grafana, MLflow | Passer rapidement | « Chaque état vient d'une opération réelle, pas d'un port ouvert. » |

Création et suivi du ticket (étape 8) :

```powershell
docker compose run --rm --no-deps jobs python -m scripts.trace_ticket --timeout 600
```

## Le moment clé : le simulateur

La sonde lit les commits Delta sans deuxième JVM. Filtrer les alertes par le numéro imprimé pour observer
séparément le premier affichage dans React. Le délai PostgreSQL exclut l’attente du rafraîchissement.

Le simulateur ouvre désormais la validation. Pour commenter la comparaison historique ci-dessous,
sélectionner « Historique réservé », puis revenir à la validation pour discuter les réglages.

1. « Avec l'ancien seuil, 25 %, nous détections 95 % des dépassements, mais 42 % des alertes étaient fausses. »
2. « Avec le modèle et le seuil actuels, 70 % des alertes sont justifiées, et nous détectons 79 % des dépassements.
   L'équipe est moins dérangée, mais davantage de dépassements lui échappent à la création. »
3. « En comptant trois points par oubli et un par fausse alerte, le coût historique passe de 6 132 à 7 132.
   Sur validation, le minimum sans plafond donne 80 alertes par jour. Pour 24 interventions quotidiennes,
   nous examinons aussi le classement actualisé à deux interventions par heure ouvrée. »

Attention : mettre le curseur à 25 % applique ce seuil au modèle **actuel** (59 % et 95 %). Les 58 % et 95 % de
l'ancienne version sont dans l'encadré « Le compromis retenu ».

Passer ensuite le coût d'un oubli de 3 à 9 : l'objectif « Coût hypothétique minimal » descend de 24 % à 10 %.
Plus un oubli coûte cher, plus il faut alerter tôt.

## Questions probables

| Question | Réponse |
|---|---|
| Pourquoi pas un modèle plus puissant ? | Random Forest et Gradient Boosting ont été testés : ils font moins bien en validation (PR-AUC 0,594 et 0,606 contre 0,626). Le Gradient Boosting gagne 0,002 sur l'ancien test, trop peu pour perdre une explication exacte. |
| Vos résultats sont-ils fiables ? | Ils viennent d'un historique généré à part, jamais utilisé pour régler le modèle. Il partage le même générateur : il ne remplace pas de vraies données. |
| Le simulateur optimise-t-il sur ce jeu ? | Non. Les seuils proposés sont calculés sur la validation, puis seulement mesurés sur le jeu réservé. |
| Pourquoi Lambda et pas Kappa ? | Kafka ne garde que 7 jours : l'historique ne peut pas en dépendre. Les deux chemins partagent le même code à partir de Silver. |
| Est-ce vraiment distribué ? | Le code est du Spark, sur un seul nœud ici : le calcul est parallèle, pas réparti sur plusieurs machines. |
| PostgreSQL n'aurait-il pas suffi ? | Pour 100 000 tickets, si, et il est plus rapide : nous l'avons mesuré. À un million, Spark démarré va jusqu'à 2,9 fois plus vite sur le cube. Nous le gardons surtout parce que le même code sert à l'historique, au flux et à l'apprentissage. |
| Pourquoi le flux n'est-il pas dans Airflow ? | Une tâche Airflow doit se terminer, un flux ne se termine jamais. Compose le maintient en marche, le DAG vérifie sa santé. |
| Un client demande l'effacement ? | Une commande l'efface de toutes les couches et un registre empêche son retour lors d'une relecture. Démontré sur des données fictives ; Kafka expire en 7 jours. |
| Pourquoi comparer les conseillers ? | Nous comparons chacun à ce qu'obtiennent des dossiers semblables, avec une marge de hasard. Ce n'est pas un classement, et seul le responsable y accède. |
| Le modèle se réentraîne-t-il seul ? | Non. Airflow produit un candidat et le compare ; une personne décide de sa mise en service. |

## Si quelque chose échoue

| Problème | Solution |
|---|---|
| Le ticket tarde | Un renouvellement planifié de Spark ajoute environ une minute. Continuer avec les étapes 10, 12 et 13. |
| Le flux s'arrête | L'interface l'annonce et garde les dernières données publiées : toutes les analyses restent utilisables. |
| ResolveIQ ne répond plus | Ouvrir Streamlit : http://127.0.0.1:18501 |
| Docker ne démarre pas | Ne **jamais** cliquer sur « Reset to factory defaults ». Vérifier d'abord que `E:` est branché. |
