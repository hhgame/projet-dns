# Vigie DNS — Backend FastAPI

Le socle fournit deux sondes HTTP sous `/api/health`. Elles sont indépendantes des 31 opérations recensées dans la [matrice Angular](docs/API_COMPATIBILITY.md). L’authentification et les routes métier restent à développer.

## Démarrage local avec PowerShell

Exécuter les commandes depuis la **racine du dépôt** dans une même session PowerShell. Prérequis : Docker Desktop en mode conteneurs Linux avec Compose, port local 8000 libre et configuration du [projet DNS](../../README.md) déjà en place. Pour obtenir une réponse positive de PostgreSQL, le service `database` doit fonctionner dans le même projet Compose et le rôle `dns_backend` doit déjà exister. Aucune installation Python sur Windows n’est nécessaire.

```powershell
$compose = @('-f', 'docker-compose.yml', '-f', 'webapp/backend/compose.dev.yml')
docker compose @compose config --quiet
docker compose @compose up --build -d --no-deps --wait --wait-timeout 35 backend
```

Le complément de développement publie uniquement `127.0.0.1:8000`. La commande cible le backend sans lancer de migration ni redémarrer les services DNS. La santé Docker repose sur `live`. Vérifier séparément `ready`.

```powershell
$api = 'http://127.0.0.1:8000/api'
Invoke-RestMethod "$api/health/live"
Invoke-RestMethod "$api/health/ready"
(Invoke-RestMethod "$api/openapi.json").paths.PSObject.Properties.Name
```

| GET | Résultat attendu |
|---|---|
| [Live](http://127.0.0.1:8000/api/health/live) | `200` et `{"status":"ok"}` si FastAPI répond, même sans PostgreSQL |
| [Ready](http://127.0.0.1:8000/api/health/ready) | `200` et `{"status":"ready"}` après `SELECT 1`, sinon `503` en cas d’indisponibilité |
| [Swagger UI](http://127.0.0.1:8000/api/docs) | Documentation interactive en développement |
| [OpenAPI](http://127.0.0.1:8000/api/openapi.json) | Schéma JSON en développement |

En cas de `503`, PowerShell signale une erreur HTTP. Vérifier `docker compose @compose ps database backend`, le réseau commun et la disponibilité du rôle. La sonde ne contrôle ni les migrations ni les droits sur chaque table.

Pour arrêter uniquement l’API, utiliser `docker compose @compose stop backend`.

## Configuration et architecture

Compose injecte les variables dans le conteneur. L’application ne lit aucun fichier de secrets. Conserver la configuration locale du projet et éviter d’afficher la configuration résolue.

| Variable du backend | Valeur ou origine |
|---|---|
| `APP_ENV` | `production` par défaut, documentation désactivée. Le complément choisit `development`. |
| `DB_HOST`, `DB_PORT` | `database` et `5432` sur `db_internal` |
| `DB_NAME` | Nom de la base du projet, par défaut `dnsfilter` |
| `DB_USER` | Seul `dns_backend` est accepté |
| `DB_PASSWORD` | Fourni par Compose depuis `DB_BACKEND_PASSWORD` |

- `app/main.py` expose la fabrique `create_app` utilisée par Uvicorn. Elle valide la configuration via `app/config.py` et gère le pool pendant le cycle de vie FastAPI.
- `app/database.py` configure Psycopg 3 synchrone avec 0 à 5 connexions par processus, 10 demandes en attente au maximum, 3 s pour la connexion et 3 s pour l’acquisition. PostgreSQL limite chaque requête à 2 s.
- `app/health.py` sépare disponibilité HTTP et accès SQL. Seule la seconde sonde emprunte une connexion. Les erreurs publiques restent génériques.

Le conteneur de développement utilise un utilisateur non privilégié et un système de fichiers en lecture seule. Le serveur ignore les en-têtes de transfert et aucune origine CORS n’est autorisée explicitement. Voir les [décisions techniques](docs/DECISIONS.md).

## Tests dans Docker

```powershell
docker compose @compose build backend-tests
docker compose @compose run --rm --no-deps backend-tests
docker compose @compose run --rm --no-deps backend-tests tests/integration.py
```

Le premier lancement de Pytest vérifie la configuration, les sondes, les erreurs, le cycle de vie et OpenAPI avec des paramètres fictifs. L’indisponibilité est reproduite sur le port 1 du conteneur de test.

Le second lancement nécessite le backend démarré et PostgreSQL disponible. Il appelle les deux sondes HTTP via `web_internal`. Le conteneur de test ne reçoit aucun identifiant SQL et ne rejoint pas `db_internal`. Reconstruire les images concernées après modification du code.
