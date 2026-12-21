#!/bin/sh
set -eu

: "${DB_HOST:?DB_HOST must be set}"
: "${DB_PORT:?DB_PORT must be set}"
: "${DB_NAME:?DB_NAME must be set}"
: "${DB_USER:?DB_USER must be set}"
: "${DB_PASSWORD:?DB_PASSWORD must be set}"
: "${DB_PROXY_PASSWORD:?DB_PROXY_PASSWORD must be set}"
: "${DB_BACKEND_PASSWORD:?DB_BACKEND_PASSWORD must be set}"

export PGPASSWORD="$DB_PASSWORD"

until pg_isready -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME"; do
    sleep 2
done

psql -v ON_ERROR_STOP=1 \
    -v proxy_password="$DB_PROXY_PASSWORD" \
    -v backend_password="$DB_BACKEND_PASSWORD" \
    -h "$DB_HOST" -p "$DB_PORT" -U "$DB_USER" -d "$DB_NAME" <<'SQL'
SELECT format(
    'CREATE ROLE dns_proxy LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L',
    :'proxy_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dns_proxy')
\gexec

SELECT format('ALTER ROLE dns_proxy PASSWORD %L', :'proxy_password')
\gexec

SELECT format(
    'CREATE ROLE dns_backend LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L',
    :'backend_password'
)
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'dns_backend')
\gexec

SELECT format('ALTER ROLE dns_backend PASSWORD %L', :'backend_password')
\gexec

SELECT format('REVOKE CONNECT, TEMPORARY ON DATABASE %I FROM PUBLIC', current_database())
\gexec

SELECT format(
    'GRANT CONNECT ON DATABASE %I TO dns_proxy, dns_backend',
    current_database()
)
\gexec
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
