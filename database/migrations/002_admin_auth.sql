BEGIN;

CREATE SCHEMA auth;
REVOKE ALL ON SCHEMA auth FROM PUBLIC;

CREATE TABLE auth.admin_users (
    id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    username TEXT NOT NULL UNIQUE
        CHECK (username COLLATE "C" ~ '^[a-z0-9._-]{3,64}$'),
    password_hash TEXT NOT NULL CHECK (btrim(password_hash) <> ''),
    is_active BOOLEAN NOT NULL DEFAULT TRUE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE auth.admin_sessions (
    token_digest BYTEA PRIMARY KEY CHECK (octet_length(token_digest) = 32),
    admin_id BIGINT NOT NULL REFERENCES auth.admin_users(id) ON DELETE RESTRICT,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    expires_at TIMESTAMPTZ NOT NULL CHECK (expires_at > created_at),
    revoked_at TIMESTAMPTZ CHECK (revoked_at >= created_at)
);

CREATE INDEX idx_admin_sessions_admin ON auth.admin_sessions (admin_id);
CREATE INDEX idx_admin_sessions_expiry ON auth.admin_sessions (expires_at);

REVOKE ALL ON auth.admin_users, auth.admin_sessions FROM PUBLIC;
GRANT USAGE ON SCHEMA auth TO dns_backend, dns_admin_cli;
GRANT INSERT (username, password_hash) ON auth.admin_users TO dns_admin_cli;
GRANT SELECT (id, username, password_hash, is_active) ON auth.admin_users TO dns_backend;
GRANT SELECT, INSERT (token_digest, admin_id, expires_at), UPDATE (revoked_at)
    ON auth.admin_sessions TO dns_backend;

-- db.init_db vérifie le groupe par défaut avant l'import.
GRANT USAGE ON SCHEMA public TO dns_importer;
GRANT SELECT (id, name, mode, is_default) ON public.dns_groups TO dns_importer;
GRANT SELECT (id, name, list_type), INSERT (name, list_type, source_type, enabled),
    UPDATE (source_type, source_url, enabled, updated_at) ON public.lists TO dns_importer;
GRANT SELECT (list_id), DELETE, INSERT (list_id, domain) ON public.domains TO dns_importer;
GRANT INSERT (group_id, list_id) ON public.group_lists TO dns_importer;
GRANT INSERT (list_id, source_name, imported_domains) ON public.list_imports TO dns_importer;

INSERT INTO public.schema_migrations (version) VALUES (:'migration_name');

COMMIT;
