#!/bin/sh
set -eu

: "${DB_HOST:?DB_HOST must be set}"
: "${DB_PORT:?DB_PORT must be set}"
: "${DB_NAME:?DB_NAME must be set}"
: "${DB_USER:?DB_USER must be set}"
: "${DB_PASSWORD:?DB_PASSWORD must be set}"
: "${DB_PROXY_PASSWORD:?DB_PROXY_PASSWORD must be set}"
: "${DB_BACKEND_PASSWORD:?DB_BACKEND_PASSWORD must be set}"
: "${DB_IMPORTER_PASSWORD:?DB_IMPORTER_PASSWORD must be set}"
: "${DB_ADMIN_CLI_PASSWORD:?DB_ADMIN_CLI_PASSWORD must be set}"

check_distinct_passwords() {
    while [ "$#" -gt 1 ]; do
        current=$1
        shift
        for other do
            if [ "$current" = "$other" ]; then
                echo "Each PostgreSQL role needs a distinct password" >&2
                exit 1
            fi
        done
    done
}

# Ordre des quatre commandes \password ci-dessous. Les paramètres restent
# internes au shell. Chaque réponse et sa confirmation occupent une ligne.
set -- "$DB_PROXY_PASSWORD" "$DB_BACKEND_PASSWORD" "$DB_IMPORTER_PASSWORD" "$DB_ADMIN_CLI_PASSWORD"
check_distinct_passwords "$DB_PASSWORD" "$@"
cr=$(printf '\r')
lf='
'
for value do
    case "$value" in
        *"$cr"*|*"$lf"*) echo "Role passwords must be single-line" >&2; exit 1 ;;
    esac
done

export PGPASSWORD="$DB_PASSWORD"

until pg_isready -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME"; do
    sleep 2
done

# Transaction indépendante des migrations numérotées. setsid empêche psql de
# préférer un terminal à stdin. Le SQL arrive séparément sur le descripteur 3.
{
    for value do
        printf '%s\n%s\n' "$value" "$value"
    done
} | setsid psql -X -w -v ON_ERROR_STOP=1 -h "$DB_HOST" -p "$DB_PORT" \
    -U "$DB_USER" -d "$DB_NAME" -f /dev/fd/3 3<<'SQL'
BEGIN;
DO $$
DECLARE
    app_role TEXT;
    private_table REGCLASS;
    logs REGCLASS := to_regclass('public.query_logs');
    accounts REGCLASS := to_regclass('auth.admin_users');
    sessions REGCLASS := to_regclass('auth.admin_sessions');
BEGIN
    FOREACH app_role IN ARRAY ARRAY['dns_proxy', 'dns_backend', 'dns_importer', 'dns_admin_cli']
    LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = app_role) THEN
            EXECUTE format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE', app_role);
        ELSIF EXISTS (
            SELECT 1 FROM pg_roles r WHERE r.rolname = app_role AND (
                NOT rolcanlogin OR rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication
                OR rolbypassrls OR EXISTS (
                    SELECT 1 FROM pg_auth_members WHERE member = r.oid OR roleid = r.oid
                )
            )
        ) THEN
            RAISE EXCEPTION 'Unexpected privileges or membership for role %', app_role;
        END IF;

        -- Contrôler les objets déjà présents avant toute rotation. Les droits
        -- par colonne (y compris via PUBLIC) échappent à has_table_privilege seul.
        IF logs IS NOT NULL AND (
            has_table_privilege(app_role, logs, 'DELETE, TRUNCATE, TRIGGER')
            OR has_any_column_privilege(app_role, logs, 'UPDATE, REFERENCES')
            OR (app_role <> 'dns_backend' AND has_any_column_privilege(app_role, logs, 'SELECT'))
            OR (app_role <> 'dns_proxy' AND has_any_column_privilege(app_role, logs, 'INSERT'))
        ) THEN
            RAISE EXCEPTION 'Forbidden privileges for % on public.query_logs', app_role;
        END IF;

        IF app_role IN ('dns_importer', 'dns_admin_cli') THEN
            FOREACH private_table IN ARRAY ARRAY[to_regclass('public.clients'), to_regclass('public.exceptions')]
            LOOP
                IF has_any_column_privilege(app_role, private_table, 'SELECT, INSERT, UPDATE, REFERENCES')
                   OR has_table_privilege(app_role, private_table, 'DELETE, TRUNCATE, TRIGGER') THEN
                    RAISE EXCEPTION 'Forbidden privileges for % on %', app_role, private_table;
                END IF;
            END LOOP;
        END IF;

        IF has_schema_privilege(app_role, to_regnamespace('auth'), 'CREATE')
           OR (app_role IN ('dns_proxy', 'dns_importer')
               AND has_schema_privilege(app_role, to_regnamespace('auth'), 'USAGE')) THEN
            RAISE EXCEPTION 'Forbidden privileges for % on schema auth', app_role;
        END IF;

        IF accounts IS NOT NULL AND (
            has_table_privilege(app_role, accounts, 'DELETE, TRUNCATE, TRIGGER')
            OR has_any_column_privilege(app_role, accounts, 'UPDATE, REFERENCES')
            OR (app_role <> 'dns_backend' AND has_any_column_privilege(app_role, accounts, 'SELECT'))
            OR (app_role <> 'dns_admin_cli' AND has_any_column_privilege(app_role, accounts, 'INSERT'))
            OR has_column_privilege(app_role, accounts, 'is_active', 'INSERT')
            OR has_column_privilege(app_role, accounts, 'id', 'INSERT')
            OR has_column_privilege(app_role, accounts, 'created_at', 'INSERT')
        ) THEN
            RAISE EXCEPTION 'Forbidden privileges for % on auth.admin_users', app_role;
        END IF;

        IF sessions IS NOT NULL AND (
            has_table_privilege(app_role, sessions, 'DELETE, TRUNCATE, TRIGGER')
            OR has_any_column_privilege(app_role, sessions, 'REFERENCES')
            OR (app_role <> 'dns_backend'
                AND has_any_column_privilege(app_role, sessions, 'SELECT, INSERT, UPDATE'))
            OR has_column_privilege(app_role, sessions, 'token_digest', 'UPDATE')
            OR has_column_privilege(app_role, sessions, 'admin_id', 'UPDATE')
            OR has_column_privilege(app_role, sessions, 'expires_at', 'UPDATE')
            OR has_column_privilege(app_role, sessions, 'created_at', 'INSERT, UPDATE')
            OR has_column_privilege(app_role, sessions, 'revoked_at', 'INSERT')
        ) THEN
            RAISE EXCEPTION 'Forbidden privileges for % on auth.admin_sessions', app_role;
        END IF;
    END LOOP;
END
$$;

SET LOCAL password_encryption = 'scram-sha-256';
\password dns_proxy
\password dns_backend
\password dns_importer
\password dns_admin_cli

SELECT format('REVOKE CONNECT, TEMPORARY ON DATABASE %I FROM PUBLIC', current_database())
\gexec

SELECT format(
    'GRANT CONNECT ON DATABASE %I TO dns_proxy, dns_backend, dns_importer, dns_admin_cli',
    current_database()
)
\gexec
COMMIT;
SQL

psql -v ON_ERROR_STOP=1 -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
    -c "CREATE TABLE IF NOT EXISTS public.schema_migrations (
        version TEXT PRIMARY KEY,
        applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
    )"

for migration in /migrations/[0-9][0-9][0-9]_*.sql; do
    [ -f "$migration" ] || continue
    version=$(basename "$migration" .sql)

    case "$version" in
        [0-9][0-9][0-9]_*) ;;
        *)
            printf 'Invalid migration filename: %s\n' "$version" >&2
            exit 1
            ;;
    esac
    case "$version" in
        *[!A-Za-z0-9_]*)
            printf 'Invalid migration filename: %s\n' "$version" >&2
            exit 1
            ;;
    esac

    applied=$(psql -v ON_ERROR_STOP=1 \
        -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
        -Atc "SELECT 1 FROM public.schema_migrations WHERE version = '$version'")

    if [ "$applied" = "1" ]; then
        printf 'Migration already applied: %s\n' "$version"
        continue
    fi

    printf 'Applying migration: %s\n' "$version"
    psql -v ON_ERROR_STOP=1 -v migration_name="$version" \
        -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" \
        -f "$migration"
done
