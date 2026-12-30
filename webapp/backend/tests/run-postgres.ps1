# Uniquement des conteneurs jetables sur une boucle locale sans reseau externe.
$ErrorActionPreference = 'Stop'
$root = (Resolve-Path "$PSScriptRoot/../../..").Path

function Invoke-TestDocker {
    & docker @args
    if ($LASTEXITCODE -ne 0) { throw "Echec Docker ($($args[0]))" }
}

$image = Invoke-TestDocker build --quiet --target test "$root/webapp/backend"
if ($image -notmatch '^sha256:[a-f0-9]{64}$') { throw "Image de test invalide" }
$db = Invoke-TestDocker run --rm -d --network none --tmpfs /var/lib/postgresql/data `
    -e POSTGRES_DB=stats_test -e POSTGRES_PASSWORD=test-postgres `
    -e POSTGRES_INITDB_ARGS=--auth-host=scram-sha-256 `
    postgres:17-alpine -c listen_addresses=127.0.0.1 -p 55432 `
    -c logging_collector=on -c log_filename=test.log
if ($db -notmatch '^[a-f0-9]{64}$') { throw "PostgreSQL de test invalide" }
try {
    for ($i = 0; $i -lt 30; $i++) {
        docker exec $db pg_isready -q -h 127.0.0.1 -p 55432 -U postgres -d stats_test
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL de test indisponible" }
    Invoke-TestDocker cp "$root/database/migrations" "${db}:/migrations"
    Invoke-TestDocker cp "$PSScriptRoot/prepare-postgres.sh" "${db}:/tmp/prepare-postgres.sh"
    Invoke-TestDocker exec $db sh /tmp/prepare-postgres.sh

    Invoke-TestDocker run --rm --network "container:$db" `
        --mount "type=bind,source=$root/dns-proxy/db.py,target=/proxy/db.py,readonly" `
        --mount "type=bind,source=$root/dns-proxy/import_lists.py,target=/proxy/import_lists.py,readonly" `
        $image tests/stats/postgres.py tests/activity/postgres_activity.py `
        tests/admin/postgres_admin.py tests/postgres_roles.py `
        tests/auth/postgres_cli.py tests/auth/postgres_sessions.py tests/auth/postgres_login.py `
        tests/auth/postgres_http.py tests/admin/postgres_routes.py tests/admin/postgres_lists.py `
        tests/admin/postgres_domains.py tests/admin/postgres_consolidation.py tests/admin/postgres_preview.py `
        tests/admin/postgres_imports.py `
        tests/admin/postgres_exceptions.py `
        tests/admin/postgres_groups.py `
        tests/admin/postgres_clients.py `
        tests/admin/postgres_configuration.py

    $api = Invoke-TestDocker run --rm -d --network "container:$db" `
        -e APP_ENV=development -e DB_HOST=127.0.0.1 -e DB_PORT=55432 -e DB_NAME=stats_test `
        -e DB_USER=dns_backend -e DB_PASSWORD=test-dns_backend `
        --entrypoint uvicorn $image app.main:create_app --factory --no-access-log --no-proxy-headers
    if ($api -notmatch '^[a-f0-9]{64}$') { throw "API de test invalide" }
    try {
        Invoke-TestDocker exec $api python -c "import socket,time
for _ in range(50):
    with socket.socket() as sock:
        if sock.connect_ex(('127.0.0.1',8000)) == 0: break
    time.sleep(0.2)
else: raise SystemExit(1)"
        Invoke-TestDocker run --rm --network "container:$db" -e TEST_LOOPBACK=1 $image tests/integration.py
    }
    finally {
        Invoke-TestDocker stop $api | Out-Null
    }
}
finally {
    Invoke-TestDocker stop $db | Out-Null
}
