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
    docker run --rm --network "container:$db" vigie-dns-stats-tests tests/stats/postgres.py
    if ($LASTEXITCODE -ne 0) { throw "Échec des tests PostgreSQL" }
}
finally {
    docker stop $db | Out-Null
}
