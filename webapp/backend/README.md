# Vigie DNS — Backend FastAPI

Le backend fournit les statistiques publiques, l’authentification, les lectures administratives, la gestion des listes et de leurs domaines et deux sondes HTTP sous `/api/health`. La [matrice Angular](docs/API_COMPATIBILITY.md) précise les opérations disponibles.

## Démarrage local avec PowerShell

Après une installation en 001, suivre la [mise à jour PostgreSQL vers 002](../../database/README.md#mise-à-jour-vers-002). Compose exige aussi les variables de l’importeur et de la CLI pour valider la configuration. Le conteneur FastAPI reçoit uniquement le mot de passe de `dns_backend`.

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

## Créer un administrateur

Utiliser un terminal interactif à la racine du dépôt. Vérifier que le projet Compose cible la bonne base, que PostgreSQL est démarré et que la migration 002 est appliquée. Remplacer `operateur` par l’identifiant choisi.

```powershell
docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml run --rm --build --no-deps admin-cli --username operateur
```

Le service ponctuel exécute `python -m app.cli.create_admin` sur le réseau `db_internal`. Il se connecte avec `dns_admin_cli` via `DB_ADMIN_CLI_PASSWORD`. FastAPI peut rester arrêté.

- L’identifiant accepte 3 à 64 lettres ASCII, chiffres, points, tirets ou underscores. La commande retire les espaces aux extrémités et convertit les lettres en minuscules. Un doublon laisse le compte existant intact.
- Saisir deux fois le mot de passe, sans le passer en argument ni rediriger l’entrée. La saisie est masquée. Les espaces comptent. Il faut au moins 15 caractères Unicode et au plus 128 unités UTF-16, comme pour le plafond Angular. Un emoji tel que 😀 occupe deux unités.
- La CLI crée uniquement le compte. Pour ouvrir une session, utiliser ensuite `POST /api/auth/login`.

## Connexion administrateur

`POST /api/auth/login` attend un corps JSON avec uniquement `username` et `password`. L’identifiant suit la même normalisation que la CLI. Le mot de passe est transmis intact, avec les limites du formulaire Angular de 8 à 128 unités UTF-16. Utiliser HTTPS ou une connexion locale protégée et ne pas consigner les saisies ni la réponse.

Le succès (`200`) fournit `username`, `role` (`ADMIN`), `token_type` (`Bearer`), `access_token` et `expires_in` (900 secondes). Toutes les réponses de connexion portent `Cache-Control: no-store`.

| Statut | Signification |
|---|---|
| `401` | Identifiants refusés, sans distinction entre compte inconnu, désactivé et mot de passe incorrect |
| `422` | Corps invalide, sans reprise des valeurs reçues |
| `429` | Limite atteinte, délai en secondes dans `Retry-After` |
| `503` | Accès à PostgreSQL indisponible |
| `500` | Erreur interne |

Chaque processus Uvicorn admet cinq tentatives par identifiant normalisé sur 60 secondes glissantes, connexions réussies comprises, et deux vérifications Argon2id simultanées. Les compteurs sont indépendants entre processus et remis à zéro au redémarrage. Voir les [limites de déploiement](docs/DECISIONS.md#connexion-http).

## Déconnexion

`POST /api/auth/logout` utilise uniquement l’en-tête `Authorization: Bearer <access_token>`, sans corps. Le succès renvoie `204` sans contenu et révoque la seule session présentée. Toutes les réponses portent `Cache-Control: no-store`.

Par convention, une déconnexion répétée ou une session expirée renvoie `401` avec `WWW-Authenticate: Bearer`. La même réponse couvre un jeton absent, malformé ou inconnu et un compte désactivé. En cas de `503` ou de `500`, la révocation n’est pas confirmée.

## Lectures administratives

Les deux routes exigent `Authorization: Bearer <access_token>` et le rôle `ADMIN`. Elles renvoient `Cache-Control: no-store`. Éviter de journaliser les URL contenant les filtres DNS, y compris côté mandataire.

- `GET /api/admin/stats` fournit sans paramètre le trafic des 24 dernières heures, 24 tranches horaires, les compteurs de configuration, les classements et les dernières requêtes.
- `GET /api/admin/logs?limit=10&offset=0&order=desc` exige ces trois paramètres. `limit` vaut toujours 10, `offset` est positif ou nul et `order` vaut `asc` ou `desc`. Les filtres facultatifs `ip`, `domain`, `group_name`, `action`, `from` et `to` se cumulent. Les bornes UTC incluent `from` et excluent `to`. La réponse conserve le `total` filtré même si `items` est vide.

Une session invalide entraîne `401`, un rôle insuffisant `403`, des paramètres invalides ou répétés `422`, une indisponibilité SQL `503` et une erreur interne `500`.

## Gestion des listes

Les quatre opérations exigent une session Bearer de rôle `ADMIN` et renvoient `Cache-Control: no-store`.

| Opération | Résultat |
|---|---|
| `GET /api/admin/lists` | `200` avec le catalogue par ID croissant, y compris les listes vides |
| `POST /api/admin/lists` | `201` avec la liste vide, sans groupe associé |
| `PATCH /api/admin/lists/{id}` | `200` avec la liste modifiée, domaines conservés |
| `DELETE /api/admin/lists/{id}` | `204` sans corps. Les domaines, associations et exceptions ciblées sont supprimés. Les groupes, exceptions globales, journaux et historiques d’import restent en base. |

Le formulaire de création exige `name`, `list_type` (`blacklist` ou `whitelist`), `source_type`, `source_url` et `enabled` (booléen). Une source `local` exige `null`, une source `remote` une URL HTTP(S) absolue sans identifiants. Aucun téléchargement. Les réponses ajoutent `id` et `domain_count`.

À la création ou au renommage, le nom doit contenir de 1 à 255 points de code Unicode après retrait des espaces externes. Le dépassement renvoie `422`. Une liste historique plus longue reste consultable et modifiable tant que son nom est conservé ou remplacé par un nom valide.

Un PATCH peut envoyer le formulaire ou uniquement les champs modifiés, par exemple `{"enabled":false}`. Pour revenir à une provenance locale, envoyer `{"source_type":"local","source_url":null}`. Une liste absente donne `404`, un doublon ou un [conflit de configuration](docs/DECISIONS.md#gestion-des-listes) donne `409` et une saisie invalide donne `422`.

La désactivation, la suppression d’une whitelist ou le retrait de son dernier domaine renvoie `409` si un groupe par défaut ou affecté à un client perdrait sa dernière whitelist active et non vide. Prévoir une autre whitelist utilisable avant le retrait. Un verrou concurrent lors de ce contrôle peut aussi provoquer un `409` temporaire. Actualiser avant de réessayer.

## Domaines d’une liste

Ces trois opérations exigent un Bearer et le rôle `ADMIN`. Les réponses portent `Cache-Control: no-store`.

| Opération | Résultat |
|---|---|
| `GET /api/admin/lists/{id}/domains?limit=10&offset=0` | `200` avec `total` après filtrage et `items` triés par domaine ASCII puis ID. Les deux paramètres sont obligatoires. Le filtre facultatif `q` recherche un fragment littéral sans distinction de casse. |
| `POST /api/admin/lists/{id}/domains` | `201` avec la liste actualisée. Le corps `{"domain":"Münich.Example."}` ajoute `xn--mnich-kva.example`. |
| `DELETE /api/admin/lists/{id}/domains/{domain_id}` | `200` avec la liste actualisée. Utiliser l’identifiant du domaine renvoyé dans `items`. |

Une page vide conserve le total filtré. Après écriture, `domain_count` compte toute la liste. Une liste absente ou un domaine absent de cette liste donne `404`. Un doublon dans la même liste ou la perte de la [dernière whitelist utilisable](docs/DECISIONS.md#gestion-des-listes) donne `409`. Une saisie invalide donne `422`.

Pour l’ajout individuel et les deux opérations d’import, le serveur retire les espaces externes et les points finaux, puis vérifie la taille avant IDNA. Le maximum est de 512 points de code Unicode par nom et 128 par label. Après conversion, les limites DNS restent de 253 caractères ASCII au total et 63 par label.

## Prévisualiser un import

`POST /api/admin/lists/{id}/import/preview` exige une session Bearer de rôle `ADMIN`. Envoyer en `multipart/form-data` uniquement le fichier non vide `file` (1 Mio maximum) et le texte `list_type` (`blacklist` ou `whitelist`). Le corps complet est limité à 1 040 Kio. Utiliser du texte UTF-8 avec ou sans BOM, des noms simples ou des lignes `hosts` IPv4/IPv6. Les alias sont acceptés et `#` introduit un commentaire.

Les deux routes retirent le chemin Windows ou Unix et les espaces ASCII aux extrémités du nom final. Un nom vide, `.`, `..`, un deux-points ou un caractère non imprimable entraîne un `422`, y compris un retour à la ligne décodé depuis `%0A` ou `%0D`. Renommer par exemple `liste-10:30.txt` en `liste-10-30.txt`. Laisser le navigateur produire le séparateur et les en-têtes du formulaire. Les paramètres multipart répétés ou ambigus sont refusés.

Le `200` contient `valid_count` (noms uniques), `duplicate_count`, `error_count`, `sample` (8 premiers noms triés), `errors` (20 premières erreurs) et `groups` (groupes du même mode). Un nom invalide donne `invalid_domain` avec son numéro de ligne. Un encodage illisible donne uniquement `invalid_encoding` avec `line: null` et aucun domaine. Ces erreurs d’analyse restent en `200`.

Liste absente `404`, type différent `409`, envoi trop volumineux `413`, formulaire invalide `422`, capacité saturée ou base indisponible `503`. L’aperçu ne conserve aucun fichier, ne télécharge rien et ne modifie ni les domaines ni l’historique.

## Confirmer un import

Après un aperçu sans erreur contenant au moins un domaine, choisir un groupe compatible et demander confirmation à l’administrateur. Envoyer à `POST /api/admin/lists/{id}/import` exactement quatre parties multipart, sans paramètre de requête.

| Partie | Contenu |
|---|---|
| `file` | Même fichier original que pour l’aperçu |
| `list_type` | `blacklist` ou `whitelist` |
| `group_id` | 1 à 16 chiffres ASCII, de 1 à 9 007 199 254 740 991 inclus, zéros initiaux admis, sans signe ni espace |
| `confirm_replace` | Texte exact `true` |

Les deux routes exigent le rôle `ADMIN` et partagent les mêmes limites de taille, 30 secondes de réception et deux traitements simultanés par processus. La confirmation réanalyse le fichier entier. En cas de succès, la liste devient locale et active, son URL est effacée, ses domaines sont remplacés et le groupe choisi rejoint les associations existantes. L’historique conserve le nom sans chemin et le nombre de domaines uniques. Le `200` contient les sept champs de la liste après validation de la transaction.

Un envoi incomplet, un identifiant mal formé ou hors limites, un fichier sans domaine ou une seule erreur d’analyse donnent `422` à la confirmation. Une liste disparue donne `404`. Un type de liste différent, ou un identifiant valide dont le groupe est introuvable ou incompatible, donne `409`. Refaire l’aperçu après correction.

**Attention** — Une confirmation peut écraser les modifications intervenues depuis l’aperçu. Éviter les écritures concurrentes depuis le portail ou l’importeur externe. Si la réponse se perd, relire la liste avant de décider de réessayer. Voir les [limites du contrat](docs/DECISIONS.md#imports-de-domaines).

## Essais avec Angular

Depuis `webapp/frontend` au commit `ebadb30`, `npm start -- --configuration integration` utilise les services HTTP réels, y compris pour la connexion et le tableau de bord. `proxy.integration.json` redirige `/api` vers `http://127.0.0.1:8000`.

Pour la recette, prévoir une base isolée en 002 et un compte fictif créé par la CLI. Tester le tableau de bord et les journaux après connexion, puis vérifier le refus d’accès après déconnexion.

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
- `app/auth/routes.py` expose la connexion et la déconnexion. `service.py` limite les tentatives et vérifie le mot de passe. `sessions.py` gère les sessions de 900 secondes fixes avec le pool `dns_backend`. `dependencies.py` fournit les contrôles d’identité et de rôle pour les routes administratives.
- `app/stats/` sépare la route HTTP, la requête agrégée et le modèle Pydantic qui contrôle les compteurs et calcule le taux.
- `app/admin/routes.py` protège le routeur commun et réutilise les lecteurs de `dashboard.py` et `logs.py`. `list_models.py` et `lists.py` gèrent les listes, `domain_models.py` et `domains.py` leurs domaines.

Le conteneur de développement utilise un utilisateur non privilégié et un système de fichiers en lecture seule. Le serveur ignore les en-têtes de transfert et aucune origine CORS n’est autorisée explicitement. Voir les [décisions techniques](docs/DECISIONS.md).

## Tests dans Docker

```powershell
docker compose @compose build backend-tests
docker compose @compose run --rm --no-deps backend-tests
docker compose @compose run --rm --no-deps backend-tests tests/integration.py
& .\webapp\backend\tests\run-postgres.ps1
```

Le premier lancement de Pytest vérifie la configuration, les sondes, les statistiques, les erreurs, le cycle de vie, OpenAPI, les identifiants, Argon2id, les refus de la CLI et la confidentialité des sessions avec des paramètres fictifs. L’indisponibilité est reproduite sur le port 1 du conteneur de test.

Le second lancement vérifie les lectures publiques et le refus des lectures administratives sans jeton via `web_internal`. Il contrôle les 16 opérations sur 13 chemins OpenAPI et le Bearer pour l’administration et la déconnexion. Il nécessite PostgreSQL disponible. Reconstruire les images concernées après modification du code.

Le script `tests/run-postgres.ps1` peut aussi être lancé seul, sans Compose ni fichier de secrets. Il démarre PostgreSQL 17 en mémoire, sans réseau externe ni port publié. Les connexions TCP utilisent SCRAM avec des identifiants fictifs. Il exécute le lanceur de migrations sur une base neuve et une base en 001, contrôle l’absence de mots de passe en clair dans les traces de rotation, vérifie les échecs et les droits, puis teste l’import et les décisions du proxy avec ses modules montés en lecture seule.

Les lectures administratives et les créations de comptes utilisent une copie par scénario. Un pseudo-terminal Linux permet de tester la commande réelle et la désactivation de l’écho. Une connexion distincte sous `dns_backend` permet de vérifier le mot de passe fictif. Seule la base des tests statistiques accorde le droit de créer des tables temporaires à `dns_backend`. Enfin, le script rejoue les quatre tests HTTP contre une API éphémère sur la même boucle locale et arrête les conteneurs de test.

`tests/auth/postgres_http.py` crée un administrateur fictif par CLI et lance Uvicorn deux fois sur la même copie isolée. Il vérifie la révocation, la persistance de la seconde session, son expiration contrôlée et l’accès public. Les tests PostgreSQL couvrent aussi deux créations CLI concurrentes, les quotas et l’annulation au `COMMIT` d’une création ou d’une révocation de session. `tests/admin/postgres_routes.py` vérifie les accès réels aux deux lectures, les données renvoyées, la concurrence et les erreurs SQL. `tests/admin/postgres_lists.py` couvre le CRUD réel, les conflits et les cascades sur des copies jetables. `tests/admin/postgres_domains.py` vérifie les domaines et les décisions du module DNS monté en lecture seule.
