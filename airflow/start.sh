#!/bin/bash
# Démarre Airflow (base PostgreSQL dédiée) : webserver + scheduler dans un conteneur.
set -euo pipefail
export PATH=/opt/airflow-venv/bin:$PATH
airflow db migrate
airflow users list | grep -qw admin || airflow users create --username admin --role Admin \
    --firstname Admin --lastname Local --email admin@example.invalid --password "$AIRFLOW_ADMIN_PASSWORD"
rm -f "$AIRFLOW_HOME"/*.pid
# Enregistre la définition actuelle du DAG avant de planifier : sinon une exécution en retard est créée
# avec l'ancienne liste de tâches et se bloque.
airflow dags reserialize
airflow webserver --port 8080 &
airflow scheduler &
# Si l'un des deux s'arrête, le conteneur s'arrête aussi : la panne reste visible.
wait -n
exit 1
