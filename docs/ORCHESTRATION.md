# Qui lance quoi : Docker Compose, le flux et Airflow

| Rôle | Responsable | Pourquoi |
|---|---|---|
| Démarrer et relancer les services | Docker Compose | Un service doit tourner en permanence ; Compose le surveille et le redémarre |
| Traiter les événements en continu | Spark Structured Streaming, lancé par Compose | Ce traitement ne se termine jamais |
| Enchaîner les traitements qui ont un début et une fin | Airflow, tous les jours à 02:00 UTC | Dépendances, reprise, durée limite, historique |

**Pourquoi le flux n'est pas une tâche du DAG.** Une tâche Airflow doit se terminer. Un flux permanent
occuperait sa place indéfiniment et empêcherait les suivantes. Le DAG vérifie donc sa santé : le connecteur
Debezium doit être en marche, sinon la tâche `controler_streaming` échoue et la chaîne s'arrête. Si le profil
« stream » est volontairement éteint, la tâche affiche un avertissement et le batch continue seul.

**Ce que le DAG exécute, dans l'ordre** : contrôle des sources, Bronze, contrôle du flux, Great Expectations,
Silver, Gold, cube, entraînement, évaluation, MLflow, prédictions, prévision de charge, dérive, contrôle des
tables servies. Soit 14 tâches, une seule à la fois.

**Un seul écrivain.** Le batch et le flux partagent Silver et Gold. Un verrou PostgreSQL les fait passer l'un
après l'autre : ils peuvent fonctionner en même temps sans se gêner, à condition d'avoir assez de mémoire.

**Le modèle en service ne change jamais seul.** Le DAG entraîne un candidat et le compare au modèle actif. La mise
en service reste une décision humaine : `python -m ml.promote`.

**Mémoire.** Airflow et le flux ouvrent chacun une machine Java. Sur ce poste de 16 Go, l'exécution complète se
fait avec le flux en pause ; il rattrape ensuite son retard depuis Kafka, sans perte.

