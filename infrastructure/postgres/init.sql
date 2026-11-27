-- =============================================================================
-- AEGIS GRAPH AUDITOR — PostgreSQL 16 Bootstrap Initialization
-- Executed once when the PostgreSQL volume is first created.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";
CREATE EXTENSION IF NOT EXISTS "pg_trgm";

ALTER DATABASE aegis_auditor SET timezone TO 'UTC';
