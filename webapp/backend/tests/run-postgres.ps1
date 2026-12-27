# PostgreSQL jetable sur boucle locale uniquement, sans volume ni réseau du projet.
$ErrorActionPreference = 'Stop'
docker build --quiet --target test -t vigie-dns-stats-tests "$PSScriptRoot/.."
if ($LASTEXITCODE -ne 0) { throw "Échec de construction de l'image de test" }

$db = docker run --rm -d --network none --tmpfs /var/lib/postgresql/data `
    -e POSTGRES_DB=stats_test -e POSTGRES_HOST_AUTH_METHOD=trust `
    postgres:17-alpine -c listen_addresses=127.0.0.1 -p 55432
if ($LASTEXITCODE -ne 0 -or $db -notmatch '^[a-f0-9]{64}$') {
    throw "Démarrage du PostgreSQL de test impossible"
}
try {
    for ($i = 0; $i -lt 30; $i++) {
        docker exec $db pg_isready -q -h 127.0.0.1 -p 55432 -U postgres -d stats_test
        if ($LASTEXITCODE -eq 0) { break }
        Start-Sleep -Seconds 1
    }
    if ($LASTEXITCODE -ne 0) { throw "PostgreSQL de test indisponible" }
    docker exec $db createuser -p 55432 -U postgres --no-superuser dns_backend
    if ($LASTEXITCODE -ne 0) { throw "Création du rôle de test impossible" }
    docker exec $db createuser -p 55432 -U postgres --no-superuser dns_proxy
    if ($LASTEXITCODE -ne 0) { throw "Création du rôle du proxy impossible" }
    $migration = (Resolve-Path "$PSScriptRoot/../../../database/migrations/001_initial_schema.sql").Path
    docker cp $migration "${db}:/tmp/001.sql"
    if ($LASTEXITCODE -ne 0) { throw "Copie de la migration de test impossible" }
    docker exec $db psql -q -p 55432 -U postgres -d stats_test -v ON_ERROR_STOP=1 `
        -v migration_name=001_initial_schema `
        -c "CREATE TABLE schema_migrations (version text PRIMARY KEY, applied_at timestamptz DEFAULT CURRENT_TIMESTAMP)" `
        -f /tmp/001.sql
    if ($LASTEXITCODE -ne 0) { throw "Initialisation du schéma de test impossible" }
    docker run --rm --network "container:$db" vigie-dns-stats-tests tests/stats/postgres.py tests/admin/postgres_admin.py
    if ($LASTEXITCODE -ne 0) { throw "Échec des tests PostgreSQL" }
}
finally {
    docker stop $db | Out-Null
}
