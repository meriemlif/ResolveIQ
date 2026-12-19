-- Source opérationnelle de DÉMONSTRATION, isolée du PFA.
-- Sous-ensemble du schéma SupportAI (users, tickets, ticket_events, feedbacks),
-- sans nom, e-mail, téléphone ni mot de passe : les comptes sont fictifs et anonymes.
-- Les contraintes de domaine sont volontairement absentes : des anomalies sont injectées
-- pour que les contrôles Great Expectations aient de vrais défauts à détecter.
CREATE SCHEMA IF NOT EXISTS support;

CREATE TABLE support.users (
    id          BIGINT PRIMARY KEY,
    role        VARCHAR(20) NOT NULL,              -- client | agent
    is_active   BOOLEAN NOT NULL DEFAULT TRUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE support.tickets (
    id              BIGINT PRIMARY KEY,
    title           VARCHAR(200),
    description     TEXT,
    status          VARCHAR(20) NOT NULL DEFAULT 'Ouvert',
    category        VARCHAR(40) DEFAULT 'Autre',
    priority        VARCHAR(20) DEFAULT 'Normale',
    channel         VARCHAR(20),                   -- ajout de la simulation
    owner_id        BIGINT,
    assigned_to_id  BIGINT,
    resolved_by_id  BIGINT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    resolved_at     TIMESTAMPTZ,
    closed_at       TIMESTAMPTZ,
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now()  -- ordonne les versions d'un ticket
);

CREATE TABLE support.ticket_events (
    id          BIGINT PRIMARY KEY,
    ticket_id   BIGINT NOT NULL,
    actor_id    BIGINT,
    action      VARCHAR(40) NOT NULL,
    detail      TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX ix_ticket_events_ticket ON support.ticket_events (ticket_id);

CREATE TABLE support.feedbacks (
    id          BIGINT PRIMARY KEY,
    ticket_id   BIGINT NOT NULL,
    client_id   BIGINT,
    agent_id    BIGINT,
    rating      SMALLINT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);

-- Identifiants du flux : plage séparée de l'historique, sûre avec plusieurs simulateurs.
CREATE SEQUENCE support.live_id START 1000000001;

-- Debezium reçoit ainsi l'image complète de la ligne avant modification.
ALTER TABLE support.tickets REPLICA IDENTITY FULL;

CREATE PUBLICATION supportai_cdc
    FOR TABLE support.tickets, support.ticket_events, support.feedbacks;
