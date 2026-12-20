#!/bin/bash
# ResolveIQ : rôle en LECTURE SEULE sur les données d'analyse, témoin de vie du flux, et base séparée
# pour les comptes de l'application (aucun lien avec les comptes du PFA). Rejouable sans effet de bord :
# exécuté à la création de la base, ou par scripts/start.ps1 sur une base déjà existante.
set -euo pipefail
psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d analytics -v pw="$RESOLVEIQ_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE resolveiq_ro LOGIN' WHERE NOT EXISTS
    (SELECT 1 FROM pg_roles WHERE rolname = 'resolveiq_ro') \gexec
ALTER ROLE resolveiq_ro LOGIN PASSWORD :'pw';
ALTER ROLE resolveiq_ro SET default_transaction_read_only = on;
ALTER ROLE resolveiq_ro SET statement_timeout = '8s';
GRANT CONNECT ON DATABASE analytics TO resolveiq_ro;
SET ROLE analytics;
CREATE TABLE IF NOT EXISTS monitoring.heartbeats (
    component TEXT PRIMARY KEY, beat_at TIMESTAMPTZ NOT NULL, started_at TIMESTAMPTZ NOT NULL);
ALTER TABLE monitoring.heartbeats ADD COLUMN IF NOT EXISTS detail JSONB NOT NULL DEFAULT '{}';
GRANT USAGE ON SCHEMA serving, monitoring TO resolveiq_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA serving, monitoring TO resolveiq_ro;
GRANT SELECT ON monitoring.heartbeats TO grafana_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA serving, monitoring GRANT SELECT ON TABLES TO resolveiq_ro;
SQL

# Comptes et sessions : base et rôle à part, qui n'ont aucun droit sur les données d'analyse.
psql -v ON_ERROR_STOP=1 -q -U "$POSTGRES_USER" -d postgres -v pw="$RESOLVEIQ_APP_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE resolveiq_app LOGIN' WHERE NOT EXISTS
    (SELECT 1 FROM pg_roles WHERE rolname = 'resolveiq_app') \gexec
ALTER ROLE resolveiq_app LOGIN PASSWORD :'pw';
SELECT 'CREATE DATABASE resolveiq OWNER resolveiq_app' WHERE NOT EXISTS
    (SELECT 1 FROM pg_database WHERE datname = 'resolveiq') \gexec
REVOKE CONNECT ON DATABASE resolveiq FROM PUBLIC;
SQL
