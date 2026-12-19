#!/bin/bash
# Rôle en LECTURE SEULE de l'API ResolveIQ et témoin de vie du flux. Rejouable sans effet de bord :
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
GRANT USAGE ON SCHEMA serving, monitoring TO resolveiq_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA serving, monitoring TO resolveiq_ro;
GRANT SELECT ON monitoring.heartbeats TO grafana_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA serving, monitoring GRANT SELECT ON TABLES TO resolveiq_ro;
SQL
