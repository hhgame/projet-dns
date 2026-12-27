#!/bin/sh
# Uniquement dans le PostgreSQL jetable du lanceur PowerShell.
set -eu
export DB_HOST=127.0.0.1 DB_PORT=55432 DB_USER=postgres DB_PASSWORD=test-postgres
export DB_PROXY_PASSWORD=test-dns_proxy DB_BACKEND_PASSWORD=test-old-backend
export DB_IMPORTER_PASSWORD=test-dns_importer DB_ADMIN_CLI_PASSWORD=test-dns_admin_cli
export PGHOST=$DB_HOST PGPORT=$DB_PORT PGUSER=$DB_USER PGPASSWORD=$DB_PASSWORD
export PGOPTIONS='-c client_min_messages=warning'

sql() {
    psql -X -qAt -v ON_ERROR_STOP=1 -d "$DB_NAME" "$@"
}

expect_failure() {
    expected=$1
    shift
    if "$@" >/tmp/migration.log 2>&1 || ! grep -Fq "$expected" /tmp/migration.log; then
        echo "Expected migration failure: $expected" >&2
        exit 1
    fi
}

export DB_NAME=stats_test
expect_failure 'DB_IMPORTER_PASSWORD must be set' env DB_IMPORTER_PASSWORD= sh /migrations/migrate.sh
expect_failure 'DB_ADMIN_CLI_PASSWORD must be set' env DB_ADMIN_CLI_PASSWORD= sh /migrations/migrate.sh
expect_failure 'distinct password' env DB_IMPORTER_PASSWORD="$DB_BACKEND_PASSWORD" sh /migrations/migrate.sh
expect_failure 'single-line' env DB_BACKEND_PASSWORD="$(printf 'invalid\nline')" sh /migrations/migrate.sh
expect_failure 'single-line' env DB_PROXY_PASSWORD="$(printf 'invalid\rline')" sh /migrations/migrate.sh
test "$(sql -c "SELECT count(*) FROM pg_roles WHERE rolname LIKE 'dns_%'")" = 0

# Observer les instructions réelles dans le journal du cluster en mémoire.
log="$PGDATA/log/test.log"
special=" test'with%and\slashes "
DB_BACKEND_PASSWORD="$special" PGOPTIONS="$PGOPTIONS -c log_statement=all" \
    sh /migrations/migrate.sh >/tmp/install.log 2>&1
PGPASSWORD="$special" sql -U dns_backend -c 'SELECT 1' >/dev/null
for role in dns_proxy dns_backend dns_importer dns_admin_cli; do
    grep -Eq "ALTER (USER|ROLE) \"?$role\"? .*SCRAM-SHA-256" "$log" || {
        echo "Missing logged SCRAM rotation for $role" >&2
        exit 1
    }
done
for secret in "$DB_PASSWORD" "$DB_PROXY_PASSWORD" "with%and" "$DB_IMPORTER_PASSWORD" "$DB_ADMIN_CLI_PASSWORD"; do
    if grep -Fq "$secret" "$log" /tmp/install.log; then
        echo "Cleartext role password logged" >&2
        exit 1
    fi
done
echo "OK: four SCRAM rotations without cleartext in server or client logs"

# Nouvelle exécution.
versions=$(sql -c 'SELECT version, applied_at FROM schema_migrations ORDER BY version')
sh /migrations/migrate.sh >/dev/null
test "$versions" = "$(sql -c 'SELECT version, applied_at FROM schema_migrations ORDER BY version')"
echo "OK: configuration checks, fresh install and repeat run"

# Les rôles sont communs au cluster. Un conflit doit bloquer leur préparation.
sql -c 'ALTER ROLE dns_importer CREATEDB'
expect_failure 'Unexpected privileges or membership' sh /migrations/migrate.sh
sql -c 'ALTER ROLE dns_importer NOCREATEDB'
echo "OK: elevated role refused"

# Rejeu sur une base déjà en 002. Les droits légitimes sur revoked_at restent permis.
sql -c 'GRANT UPDATE (expires_at) ON auth.admin_sessions TO dns_backend'
expect_failure 'dns_backend on auth.admin_sessions' sh /migrations/migrate.sh
sql -c 'REVOKE UPDATE (expires_at) ON auth.admin_sessions FROM dns_backend'
sql -c 'GRANT SELECT (password_hash) ON auth.admin_users TO dns_admin_cli'
expect_failure 'dns_admin_cli on auth.admin_users' sh /migrations/migrate.sh
sql -c 'REVOKE SELECT (password_hash) ON auth.admin_users FROM dns_admin_cli'
sql -c 'GRANT USAGE ON SCHEMA auth TO dns_proxy'
expect_failure 'dns_proxy on schema auth' sh /migrations/migrate.sh
sql -c 'REVOKE USAGE ON SCHEMA auth FROM dns_proxy'
sql -c 'GRANT SELECT (ip_address) ON public.clients TO PUBLIC'
expect_failure 'dns_importer on clients' sh /migrations/migrate.sh
sql -c 'REVOKE SELECT (ip_address) ON public.clients FROM PUBLIC'
echo "OK: unexpected authentication privileges and PUBLIC grant refused on rerun"

# La base des tests statistiques est la seule à accorder TEMP au backend.
sql -c 'CREATE DATABASE temp_stats TEMPLATE stats_test'
sql -c 'REVOKE ALL ON DATABASE temp_stats FROM PUBLIC'
sql -c 'GRANT CONNECT, TEMPORARY ON DATABASE temp_stats TO dns_backend'
sql -c 'CREATE DATABASE upgrade_test'
export DB_NAME=upgrade_test
sql -c 'CREATE TABLE schema_migrations (version text PRIMARY KEY, applied_at timestamptz DEFAULT CURRENT_TIMESTAMP)'
sql -v migration_name=001_initial_schema -f /migrations/001_initial_schema.sql
sql <<'SQL'
INSERT INTO query_logs (client_ip, domain, qtype, action)
VALUES ('192.0.2.1', 'legacy.example', 'A', 'ALLOWED');
INSERT INTO list_imports (source_name, imported_domains, performed_by)
VALUES ('legacy.txt', 1, 'dns_backend');
-- Échec imposé à la dernière écriture de 002, après le DDL et les GRANT.
ALTER TABLE schema_migrations ADD CONSTRAINT fail_002 CHECK (version = '001_initial_schema');
SQL
old_backend_password=$DB_BACKEND_PASSWORD
export DB_BACKEND_PASSWORD=test-dns_backend

# En 001, le contrôle doit refuser le droit existant avant la rotation, sans le retirer.
sql -c 'GRANT SELECT ON public.query_logs TO dns_importer'
expect_failure 'dns_importer on public.query_logs' sh /migrations/migrate.sh
test "$(sql -c "SELECT has_table_privilege('dns_importer', 'public.query_logs', 'SELECT')")" = t
sql -c 'REVOKE SELECT ON public.query_logs FROM dns_importer'
sql -c 'GRANT SELECT (client_ip) ON public.query_logs TO dns_importer'
expect_failure 'dns_importer on public.query_logs' sh /migrations/migrate.sh
test "$(sql -c "SELECT has_column_privilege('dns_importer', 'public.query_logs', 'client_ip', 'SELECT')")" = t
sql -c 'REVOKE SELECT (client_ip) ON public.query_logs FROM dns_importer'
PGPASSWORD="$old_backend_password" sql -U dns_backend -c 'SELECT 1' >/dev/null
echo "OK: pre-existing table and column grants refused before rotation and preserved"

check_rotation() {
    PGPASSWORD="$DB_BACKEND_PASSWORD" sql -U dns_backend -c 'SELECT 1' >/dev/null
    expect_failure 'password authentication failed' env PGPASSWORD="$old_backend_password" \
        psql -X -U dns_backend -d "$DB_NAME" -c 'SELECT 1'
}

expect_failure 'fail_002' sh /migrations/migrate.sh
test "$(sql -c "SELECT to_regnamespace('auth') IS NULL AND NOT has_table_privilege('dns_importer', 'domains', 'DELETE')")" = t
test "$(sql -c 'SELECT version FROM schema_migrations')" = 001_initial_schema
check_rotation
sql -c 'ALTER TABLE schema_migrations DROP CONSTRAINT fail_002'
sh /migrations/migrate.sh >/dev/null
check_rotation
echo "OK: rollback of 002, independent role rotation and upgrade retry"
