# Image unique de la plateforme : une seule copie de Spark et de ses dépendances sur le disque.
# Airflow vit dans son propre environnement virtuel, ses versions ne se mélangent pas aux autres.
FROM python:3.11-slim-bookworm

RUN apt-get update \
    && apt-get install -y --no-install-recommends openjdk-17-jre-headless curl procps tini \
    && rm -rf /var/lib/apt/lists/*
ENV JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64

ARG AIRFLOW_VERSION=2.10.4
RUN python -m venv /opt/airflow-venv \
    && /opt/airflow-venv/bin/pip install --no-cache-dir \
        "apache-airflow==${AIRFLOW_VERSION}" psycopg2-binary \
        --constraint "https://raw.githubusercontent.com/apache/airflow/constraints-${AIRFLOW_VERSION}/constraints-3.11.txt"

COPY requirements/platform.txt /tmp/platform.txt
RUN pip install --no-cache-dir -r /tmp/platform.txt

# Connecteurs JVM figés dans l'image : aucun téléchargement au démarrage des traitements.
RUN set -eu; cd "$(python -c 'import pyspark,os; print(os.path.dirname(pyspark.__file__))')/jars"; \
    for path in \
        io/delta/delta-spark_2.12/3.2.1/delta-spark_2.12-3.2.1.jar \
        io/delta/delta-storage/3.2.1/delta-storage-3.2.1.jar \
        org/apache/spark/spark-sql-kafka-0-10_2.12/3.5.3/spark-sql-kafka-0-10_2.12-3.5.3.jar \
        org/apache/spark/spark-token-provider-kafka-0-10_2.12/3.5.3/spark-token-provider-kafka-0-10_2.12-3.5.3.jar \
        org/apache/kafka/kafka-clients/3.4.1/kafka-clients-3.4.1.jar \
        org/apache/commons/commons-pool2/2.11.1/commons-pool2-2.11.1.jar \
        org/postgresql/postgresql/42.7.4/postgresql-42.7.4.jar; \
    do curl -fsSLO --retry 3 "https://repo1.maven.org/maven2/$path"; done

# MLflow 2.19 n'est pas compatible avec SQLAlchemy 2.1 ; le venv d'Airflow garde sa version.
RUN pip install --no-cache-dir "SQLAlchemy==2.0.36"

ENV PYTHONPATH=/app PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 \
    PYSPARK_PYTHON=/usr/local/bin/python GX_ANALYTICS_ENABLED=false

RUN useradd --uid 10001 --create-home platform \
    && mkdir -p /app /data /opt/airflow \
    && chown -R platform:platform /app /data /opt/airflow
USER platform
WORKDIR /app
ENTRYPOINT ["tini", "--"]
