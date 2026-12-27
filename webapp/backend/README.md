# Vigie DNS — Backend FastAPI

Le backend fournit les statistiques publiques et deux sondes HTTP sous `/api/health`. Seules les statistiques font partie des 31 opérations de la [matrice Angular](docs/API_COMPATIBILITY.md). L’authentification reste en attente.

## Démarrage local avec PowerShell

Après une installation en 001, suivre la [mise à jour PostgreSQL vers 002](../../database/README.md#mise-à-jour-vers-002). Compose exige aussi les variables de l’importeur et de la future CLI pour valider la configuration. Le conteneur FastAPI reçoit uniquement le mot de passe de `dns_backend`.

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
Invoke-RestMethod "$api/public/stats" | ConvertTo-Json
(Invoke-RestMethod "$api/openapi.json").paths.PSObject.Properties.Name
```

| GET | Résultat attendu |
|---|---|
| [Live](http://127.0.0.1:8000/api/health/live) | `200` et `{"status":"ok"}` si FastAPI répond, même sans PostgreSQL |
| [Ready](http://127.0.0.1:8000/api/health/ready) | `200` et `{"status":"ready"}` après `SELECT 1`, sinon `503` en cas d’indisponibilité |
| [Statistiques publiques](http://127.0.0.1:8000/api/public/stats) | `200` avec agrégats, `503` si la base est indisponible, `500` si les compteurs sont invalides |
| [Swagger UI](http://127.0.0.1:8000/api/docs) | Documentation interactive en développement |
| [OpenAPI](http://127.0.0.1:8000/api/openapi.json) | Schéma JSON en développement |

En cas de `503`, PowerShell signale une erreur HTTP. Vérifier `docker compose @compose ps database backend`, le réseau commun et la disponibilité du rôle. La sonde ne contrôle ni les migrations ni les droits sur chaque table.

Pour arrêter uniquement l’API, utiliser `docker compose @compose stop backend`.

## Statistiques publiques

`GET /api/public/stats` ne demande ni jeton ni paramètre. La réponse porte l’en-tête `Cache-Control: no-store`. Elle contient uniquement les compteurs suivants et, en présence de trafic, un pourcentage.

- `total`, `allowed` et `blocked` comptent les décisions DNS des 24 dernières heures. Le total doit égaler la somme des deux décisions.
- `block_rate` est le pourcentage bloqué, arrondi à deux décimales. Sans trafic, la réponse conserve les cinq compteurs et omet cette clé.
- `active_lists` et `total_domains` décrivent les listes activées et leurs domaines distincts à l’instant de lecture.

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
- `app/stats/` sépare la route HTTP, la requête agrégée et le modèle Pydantic qui contrôle les compteurs et calcule le taux.
- `app/admin/` contient uniquement les modèles et les lecteurs internes du tableau de bord et des journaux. Aucun routeur administratif n’est enregistré. Les deux adresses prévues renvoient `404` jusqu’au raccordement sécurisé en phase 4B.

Le conteneur de développement utilise un utilisateur non privilégié et un système de fichiers en lecture seule. Le serveur ignore les en-têtes de transfert et aucune origine CORS n’est autorisée explicitement. Voir les [décisions techniques](docs/DECISIONS.md).

## Tests dans Docker

```powershell
docker compose @compose build backend-tests
docker compose @compose run --rm --no-deps backend-tests
docker compose @compose run --rm --no-deps backend-tests tests/integration.py
& .\webapp\backend\tests\run-postgres.ps1
```

Le premier lancement de Pytest vérifie la configuration, les sondes, les statistiques, les erreurs, le cycle de vie et OpenAPI avec des paramètres fictifs. L’indisponibilité est reproduite sur le port 1 du conteneur de test.

Le second lancement appelle les trois routes du backend démarré via `web_internal`, sans accès direct à la base. Il contrôle aussi l’absence de routes administratives en HTTP et dans OpenAPI. Il nécessite PostgreSQL disponible. Reconstruire les images concernées après modification du code.

Le script `tests/run-postgres.ps1` peut aussi être lancé seul, sans Compose ni fichier de secrets. Il démarre PostgreSQL 17 en mémoire, sans réseau externe ni port publié. Les connexions TCP utilisent SCRAM avec des identifiants fictifs. Il exécute le lanceur de migrations sur une base neuve et une base en 001, vérifie les échecs et les droits, puis teste l’import et les décisions du proxy avec ses modules montés en lecture seule.

Les lectures administratives utilisent une copie par scénario. Seule la base des tests statistiques accorde le droit de créer des tables temporaires à `dns_backend`. Enfin, le script rejoue les quatre tests HTTP contre une API éphémère sur la même boucle locale et arrête les conteneurs de test.
