# Vigie DNS — Backend FastAPI

Le backend fournit les statistiques publiques, l’activité personnelle sous condition réseau, l’authentification, les lectures administratives, la gestion des listes, domaines, exceptions, groupes et clients IP ainsi que deux sondes HTTP sous `/api/health`. La [matrice Angular](docs/API_COMPATIBILITY.md) précise les opérations disponibles.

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

## Écritures de configuration

Les créations et modifications JSON de listes, domaines, exceptions, groupes et clients acceptent au plus 64 Kio par corps. Toute propriété répétée, même avec deux écritures équivalentes du nom, et tout dépassement donnent `422`. L’authentification et les imports multipart conservent leurs propres règles.

**Exploitation** — Suspendre l’importeur externe pendant les modifications administratives. La cohérence d’une décision DNS pendant un changement de configuration reste à corriger côté proxy. Voir les [limites de concurrence](docs/DECISIONS.md#coordination-avec-le-proxy-dns).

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

Pour les exceptions, l’ajout individuel et les deux opérations d’import, le serveur retire les espaces externes et les points finaux, puis vérifie la taille avant IDNA. Le maximum est de 512 points de code Unicode par nom et 128 par label. Après conversion, les limites DNS restent de 253 caractères ASCII au total et 63 par label.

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

## Exceptions de blacklist

Les 15 opérations sur les exceptions, groupes, associations et clients exigent une session Bearer de rôle `ADMIN`. Elles renvoient `Cache-Control: no-store` et refusent les paramètres de requête et les champs inconnus. Les requêtes `GET`, `PUT` et `DELETE` ne prennent aucun corps.

`GET /api/admin/exceptions` renvoie les exceptions par identifiant croissant. `POST` sur ce chemin crée une exception (`201`) avec `domain` et `list_id`. Fournir explicitement `null` pour une portée globale ou l’ID d’une blacklist, même désactivée.

`PATCH /api/admin/exceptions/{id}` conserve les champs omis. Envoyer `{"list_id":null}` pour passer en portée globale. `DELETE` sur ce chemin retire seulement l’exception (`204`). Une cible absente donne `404`, un doublon de même portée `409` et une whitelist ciblée `422`. Une autre blacklist peut toujours bloquer un domaine couvert par une exception ciblée.

## Groupes et associations

`GET /api/admin/groups` liste les groupes. Créer par `POST` avec `name` et `mode` uniquement (`blacklist` ou `whitelist`). Le nom est unique après retrait des espaces externes et la casse est significative. Le nouveau groupe est sans client, sans liste et sans statut par défaut.

À la création et au renommage, fournir de 1 à 255 points de code Unicode après retrait des espaces externes. Les contrôles ASCII restants (U+0000 à U+001F et U+007F) sont refusés avec `422`. Une fiche existante dont le nom est plus long reste lisible et modifiable sans renommage.

`PATCH /api/admin/groups/{id}` accepte les champs modifiés. Envoyer `{"is_default":true}` pour désigner le groupe par défaut en une transaction. Avant de changer le mode, retirer les associations et, si nécessaire, désigner un autre groupe par défaut. Le `DELETE` refuse un groupe par défaut ou encore affecté à des clients (`409`).

`GET /api/admin/groups/{group_id}/lists` renvoie les listes associées, y compris les inactives. Ajouter `/{list_id}` puis envoyer `PUT` pour associer ou `DELETE` pour dissocier, sans corps (`204`). Ajouter les nouvelles associations avant de retirer les anciennes. Les appels sont indépendants. En cas d’échec, relire les liens déjà enregistrés.

On peut préparer un groupe en mode whitelist sans liste associée. Pour le promouvoir ou lui affecter des clients, associer au moins une whitelist active contenant un domaine. Le serveur protège la dernière liste utilisable dès que le groupe est par défaut ou affecté à un client. Un retrait peut aussi recevoir un `409` temporaire si le groupe est verrouillé. Relire la configuration avant de réessayer.

## Clients IP

`GET /api/admin/clients` renvoie les fiches par identifiant croissant. Pour créer une fiche (`POST`, réponse `201`), fournir `ip_address` et `group_id`. Le nom `name` est facultatif et vaut par défaut la chaîne vide. L’adresse doit être une IPv4 ou IPv6 hôte, sans préfixe, zone ni port. Une IPv4 et sa forme IPv6 mappée restent deux adresses distinctes.

`PATCH /api/admin/clients/{id}` conserve les champs omis. Aucun champ n’accepte `null` (`422`). Une fiche absente donne `404` avant le contrôle du groupe. Un groupe absent donne aussi `404`. Le `409` couvre une IP déjà affectée, un groupe en mode whitelist sans liste utilisable ou un conflit concurrent.

`DELETE /api/admin/clients/{id}` retire la fiche (`204`). L’ancienne IP relève alors du groupe par défaut. Changer ce groupe ne réaffecte aucune fiche. Les journaux conservent les décisions antérieures.

### Contrôle des anciennes fiches IP

Avant la recette, compter les préfixes incompatibles avec le contrat hôte. Cette lecture ne renvoie aucune adresse.

```sql
SELECT count(*) AS fiches_incompatibles
FROM public.clients
WHERE masklen(ip_address) <> CASE family(ip_address) WHEN 4 THEN 32 ELSE 128 END;
```

Si le résultat est positif, faire examiner les fiches par le responsable des données avant la recette. Une seule adresse avec masque non hôte suffit à provoquer un `500` sur le catalogue. Une modification du nom seule échoue et la transaction est annulée. Confirmer l’intention et l’unicité de chaque adresse avant toute correction explicite. Ne jamais retirer les masques en masse.

## Essais avec Angular

Depuis `webapp/frontend` au commit `ebadb30`, `npm start -- --configuration integration` utilise les services HTTP réels, y compris pour la connexion et le tableau de bord. `proxy.integration.json` redirige `/api` vers `http://127.0.0.1:8000`.

Pour la recette, prévoir une base isolée en 002 et un compte fictif créé par la CLI. Tester après connexion le tableau de bord et les journaux, puis les exceptions, associations et affectations IP. Vérifier le refus d’accès après déconnexion.

## Statistiques publiques

`GET /api/public/stats` ne demande ni jeton ni paramètre. La réponse porte l’en-tête `Cache-Control: no-store`. Elle contient uniquement les compteurs suivants et, en présence de trafic, un pourcentage.

- `total`, `allowed` et `blocked` comptent les décisions DNS des 24 dernières heures. Le total doit égaler la somme des deux décisions.
- `block_rate` est le pourcentage bloqué, arrondi à deux décimales. Sans trafic, la réponse conserve les cinq compteurs et omet cette clé.
- `active_lists` et `total_domains` décrivent les listes activées et leurs domaines distincts à l’instant de lecture.

## Activité personnelle

`GET /api/me/activity` est sans session administrateur et **fermé par défaut** en développement comme en production. Une source interdite reçoit `403` avant toute lecture du corps, même avec des paramètres invalides. Un jeton administrateur ne donne aucun droit supplémentaire. Pour une source autorisée, les paramètres, un corps annoncé ou reçu et une réception incomplète donnent `422`. Le contrôle de fin du flux est limité à une seconde. Toutes les réponses portent `Cache-Control: no-store`.

Pour une source isolée, `200` contient son IP, le nom et le mode de son groupe actuel, les compteurs des dernières 24 heures et les 100 dernières décisions au maximum, de la plus récente à la plus ancienne. Sans trafic, les compteurs valent zéro, `logs` vaut `[]` et `block_rate` est absent. Le serveur ne produit pas de `204`. Une panne SQL donne `503`, une incohérence interne `500`.

### Conditions d’ouverture

L’accès est fermé par défaut. En mode `direct`, le backend utilise le pair TCP d’Uvicorn avec `--no-proxy-headers` et refuse les en-têtes de transfert. En mode `proxy`, le middleware n’ajoute la source au scope que si le pair TCP est une IP proxy de confiance configurée, si `X-Forwarded-For` et `X-Real-IP` sont uniques et identiques, et si `X-Forwarded-Proto` vaut `https`. Les en-têtes `Forwarded`, `Via` et les autres variantes `X-Forwarded-*` ferment l’accès. Nginx doit être le seul point d’entrée du service web et écraser ces en-têtes avec `$remote_addr`.

Cette chaîne établit l’adresse source observée par Nginx, pas une identité utilisateur. Une IP partagée par NAT ne permet pas de distinguer les appareils et expose le même historique à chacun. **Ne pas autoriser les passerelles, les IP partagées ou des réseaux entiers.**

Avant d’activer ce mode sur un réseau de test dédié, vérifier les points suivants.

1. Comparer les sources HTTP et DNS de deux postes distincts avec des requêtes identifiables, en IPv4 et en IPv6 si disponible. Chaque poste doit conserver la même adresse sur les deux chemins, sans traduction ni résolution mutualisée.
2. Garantir une adresse exclusive et stable pendant toute la fenêtre consultable. En cas de changement de titulaire, suspendre l’accès avant réattribution et attendre la sortie de l’ancien trafic de la fenêtre. Une fiche client ne prouve pas cette exclusivité.
3. Protéger le transport, le routage, les traces et les caches. Vérifier les refus pour un troisième poste, les tentatives de sélection d’adresse et les en-têtes de transfert. Valider la durée de consultation et la politique de conservation avec l’équipe.
4. Seulement après validation, choisir `direct` ou `proxy` selon le chemin réseau et fournir à `ACTIVITY_DIRECT_IPS` les seules adresses hôtes client validées, séparées par des virgules. En mode proxy, `ACTIVITY_PROXY_IPS` doit contenir l’adresse exacte du conteneur Nginx. Redémarrer le backend après toute modification. Pour refermer, revenir à `disabled`.

Sur le Compose de production, Nginx utilise `172.30.0.2` sur `web_internal`, réservée hors de la plage dynamique `172.30.0.16/28`. Pour un seul poste de test, mettre dans `.env` ses valeurs exactes (remplacer l’IP d’exemple par la source observée par Nginx), puis recréer uniquement le backend :

```dotenv
ACTIVITY_MODE=proxy
ACTIVITY_PROXY_IPS=172.30.0.2
ACTIVITY_DIRECT_IPS=192.168.199.50
```

```bash
docker compose up -d --force-recreate backend
```

La source configurée doit être stable et non partagée. Si Nginx est derrière un autre proxy ou un tunnel, ne pas activer ce mode avant d’avoir défini et testé la chaîne de confiance réelle.

**Point ouvert avant intégration** — Le journal standard de `dnslib` dans le proxy DNS contient les IP et domaines, y compris lors de requêtes réussies. Coordonner avec Hugo la réduction de ces traces et vérifier leur accès et leur conservation.

Derrière un mandataire, garder l’accès fermé jusqu’à définition, implémentation et recette d’une chaîne de confiance spécifique. Voir les [décisions de la phase 5](docs/DECISIONS.md#activité-personnelle).

## Configuration et architecture

Compose injecte les variables dans le conteneur. L’application ne lit aucun fichier de secrets. Conserver la configuration locale du projet et éviter d’afficher la configuration résolue.

| Variable du backend | Valeur ou origine |
|---|---|
| `APP_ENV` | `production` par défaut, documentation désactivée. Le complément choisit `development`. |
| `ACTIVITY_MODE` | `disabled` par défaut ; `direct` ou `proxy` uniquement après validation réseau |
| `ACTIVITY_DIRECT_IPS` | Liste vide par défaut. IP client exactes, sans réseau, zone, port, nom DNS ni joker. |
| `ACTIVITY_PROXY_IPS` | Liste vide par défaut. IP proxy exacte et de confiance ; nécessaire en mode `proxy`. |
| `DB_HOST`, `DB_PORT` | `database` et `5432` sur `db_internal` |
| `DB_NAME` | Nom de la base du projet, par défaut `dnsfilter` |
| `DB_USER` | Seul `dns_backend` est accepté |
| `DB_PASSWORD` | Fourni par Compose depuis `DB_BACKEND_PASSWORD` |

- `app/main.py` expose la fabrique `create_app` utilisée par Uvicorn. Elle valide la configuration via `app/config.py` et gère le pool pendant le cycle de vie FastAPI.
- `app/database.py` configure Psycopg 3 synchrone avec 0 à 5 connexions par processus, 10 demandes en attente au maximum, 3 s pour la connexion et 3 s pour l’acquisition. PostgreSQL limite chaque requête à 2 s.
- `app/health.py` sépare disponibilité HTTP et accès SQL. Seule la seconde sonde emprunte une connexion. Les erreurs publiques restent génériques.
- `app/auth/routes.py` expose la connexion et la déconnexion. `service.py` limite les tentatives et vérifie le mot de passe. `sessions.py` gère les sessions de 900 secondes fixes avec le pool `dns_backend`. `dependencies.py` fournit les contrôles d’identité et de rôle pour les routes administratives.
- `app/stats/` sépare la route HTTP, la requête agrégée et le modèle Pydantic qui contrôle les compteurs et calcule le taux.
- `app/activity/` contrôle la source, lit un instantané limité à cette IP et valide la réponse personnelle.
- `app/admin/routes.py` protège le routeur commun et réutilise les lecteurs de `dashboard.py` et `logs.py`. `list_models.py` et `lists.py` gèrent les listes, `domain_models.py` et `domains.py` leurs domaines. `exceptions.py`, `groups.py` et `clients.py` regroupent les modèles, les règles et les requêtes de chaque ressource.

Le backend de production est joignable depuis Nginx sur `web_internal` et PostgreSQL sur `db_internal`, sans port publié. Le conteneur utilise un utilisateur non privilégié, un système de fichiers en lecture seule et Uvicorn avec `--no-proxy-headers`. Aucune origine CORS n’est autorisée explicitement. Voir les [décisions techniques](docs/DECISIONS.md).

## Tests dans Docker

```powershell
docker compose @compose build backend-tests
docker compose @compose run --rm --no-deps backend-tests
docker compose @compose run --rm --no-deps backend-tests tests/integration.py
& .\webapp\backend\tests\run-postgres.ps1
```

Le premier lancement de Pytest vérifie la configuration, les sondes, les statistiques, les erreurs, le cycle de vie, OpenAPI, les identifiants, Argon2id, les refus de la CLI et la confidentialité des sessions avec des paramètres fictifs. L’indisponibilité est reproduite sur le port 1 du conteneur de test.

Le second lancement attend le refus de l’activité personnelle sur le réseau partagé. Il vérifie les lectures publiques et le refus des lectures administratives sans jeton via `web_internal`. Il contrôle les 32 opérations sur 22 chemins OpenAPI et le Bearer pour l’administration et la déconnexion. Il nécessite PostgreSQL disponible. Reconstruire les images concernées après modification du code.

Le script `tests/run-postgres.ps1` peut aussi être lancé seul, sans Compose ni fichier de secrets. Il démarre PostgreSQL 17 en mémoire, sans réseau externe ni port publié. Les connexions TCP utilisent SCRAM avec des identifiants fictifs. Il exécute le lanceur de migrations sur une base neuve et une base en 001, contrôle l’absence de mots de passe en clair dans les traces de rotation, vérifie les échecs et les droits, puis teste l’import et les décisions du proxy avec ses modules montés en lecture seule.

Les lectures administratives et les créations de comptes utilisent une copie par scénario. Un pseudo-terminal Linux permet de tester la commande réelle et la désactivation de l’écho. Une connexion distincte sous `dns_backend` permet de vérifier le mot de passe fictif. Seule la base des tests statistiques accorde le droit de créer des tables temporaires à `dns_backend`. Enfin, le script rejoue les cinq tests HTTP contre une API éphémère sur la même boucle locale et arrête les conteneurs de test.

`tests/auth/postgres_http.py` crée un administrateur fictif par CLI et lance Uvicorn deux fois sur la même copie isolée. Il vérifie la révocation, la persistance de la seconde session, son expiration contrôlée et l’accès public. Les tests PostgreSQL couvrent aussi deux créations CLI concurrentes, les quotas et l’annulation au `COMMIT` d’une création ou d’une révocation de session. `tests/admin/postgres_routes.py` vérifie les accès réels aux deux lectures, les données renvoyées, la concurrence et les erreurs SQL. `tests/admin/postgres_lists.py` couvre le CRUD réel, les conflits et les cascades sur des copies jetables. `tests/admin/postgres_domains.py` vérifie les domaines et les décisions du module DNS monté en lecture seule. Les scénarios `postgres_exceptions.py`, `postgres_groups.py` et `postgres_clients.py` vérifient les effets croisés sur le filtrage, les écritures concurrentes et les annulations au `COMMIT`.
