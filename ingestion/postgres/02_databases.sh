#!/bin/bash
# Bases et rôles à privilèges limités. Les mots de passe viennent de .env, jamais du dépôt.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -U "$POSTGRES_USER" -d support_ops \
  -v source_pw="$SOURCE_PASSWORD" -v cdc_pw="$CDC_PASSWORD" -v analytics_pw="$ANALYTICS_PASSWORD" \
  -v grafana_pw="$GRAFANA_DB_PASSWORD" -v airflow_pw="$AIRFLOW_DB_PASSWORD" \
  -v mlflow_pw="$MLFLOW_DB_PASSWORD" <<'SQL'
CREATE ROLE source_app LOGIN PASSWORD :'source_pw';              -- simulateur de l'application
CREATE ROLE cdc_reader LOGIN REPLICATION PASSWORD :'cdc_pw';     -- Debezium : lecture seule
CREATE ROLE analytics LOGIN PASSWORD :'analytics_pw';            -- pipeline et dashboard
CREATE ROLE grafana_ro LOGIN PASSWORD :'grafana_pw';             -- Grafana : lecture seule
CREATE ROLE airflow LOGIN PASSWORD :'airflow_pw';
CREATE ROLE mlflow LOGIN PASSWORD :'mlflow_pw';
GRANT USAGE ON SCHEMA support TO source_app, cdc_reader;
GRANT SELECT, INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA support TO source_app;
GRANT USAGE ON SEQUENCE support.live_id TO source_app;
GRANT SELECT ON ALL TABLES IN SCHEMA support TO cdc_reader;
CREATE DATABASE analytics OWNER analytics;
CREATE DATABASE airflow OWNER airflow;
CREATE DATABASE mlflow OWNER mlflow;
REVOKE CONNECT ON DATABASE support_ops, analytics, airflow, mlflow FROM PUBLIC;
GRANT CONNECT ON DATABASE support_ops TO source_app, cdc_reader;
GRANT CONNECT ON DATABASE analytics TO grafana_ro;
\connect analytics
SET ROLE analytics;
CREATE SCHEMA serving;      -- copies des tables Gold lues par le dashboard
CREATE SCHEMA monitoring;   -- mesures techniques des traitements, lues par Grafana
CREATE TABLE monitoring.stream_batches (
    batch_id BIGINT, finished_at TIMESTAMPTZ NOT NULL DEFAULT now(), events INTEGER NOT NULL,
    rejected INTEGER NOT NULL, duplicates INTEGER NOT NULL, duration_ms INTEGER NOT NULL,
    lag_seconds DOUBLE PRECISION, backlog INTEGER);
CREATE TABLE monitoring.job_runs (
    job TEXT NOT NULL, started_at TIMESTAMPTZ NOT NULL, finished_at TIMESTAMPTZ NOT NULL,
    status TEXT NOT NULL, rows_processed BIGINT, message TEXT);
CREATE TABLE monitoring.quality_results (
    run_at TIMESTAMPTZ NOT NULL DEFAULT now(), source TEXT NOT NULL, table_name TEXT NOT NULL,
    expectation TEXT NOT NULL, column_name TEXT, success BOOLEAN NOT NULL, evaluated BIGINT,
    unexpected BIGINT, unexpected_percent DOUBLE PRECISION);
GRANT USAGE ON SCHEMA serving, monitoring TO grafana_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA monitoring TO grafana_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA serving, monitoring GRANT SELECT ON TABLES TO grafana_ro;
SQL
