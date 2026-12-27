# Vigie DNS — contrat d’interface Angular et FastAPI

**Point d’avancement du 27 décembre 2026** · Contrat provisoire pour le développement de FastAPI.

**Périmètre** — Angular prépare **30 opérations HTTP**. Comparaison effectuée avec `origin/feature/backend` au commit `4497c65`, sur la base de `webapp/backend/app/main.py`, des routeurs, des modèles Pydantic et des requêtes SQL. Les 30 couples méthode et chemin concordent avec `webapp/backend/docs/API_COMPATIBILITY.md`. Cette matrice se réfère au frontend `5adec12` et classe encore comme proposées 15 opérations désormais codées côté Angular (exceptions, groupes, associations et clients). Les exemples sont fictifs.

**Travail ultérieur** — La section 6 présente une option de renouvellement de session. Angular ne l’appelle pas.

[Avancement](#1-état-davancement) · [Inventaire et conventions](#2-contrat-des-opérations-appelées-par-angular) · [Session et lectures](#3-session-statistiques-activité-et-journaux) · [Configuration du filtrage](#4-configuration-du-filtrage) · [Clients IP](#clients-ip) · [Erreurs](#5-erreurs-et-comportement-attendu) · [Propositions](#6-opérations-futures-à-valider) · [Intégration](#7-intégration-et-sécurité) · [Recette](#8-décisions-et-recette-commune)

## 1. État d’avancement

Le portail est une application Angular 21.2 standalone rendue dans le navigateur, sans SSR. Il utilise TypeScript 5.9 strict, Angular Router, les signaux, les formulaires réactifs et `NgModel`, `HttpClient`, RxJS 7.8 et CSS. Les tests utilisent Vitest, jsdom et `HttpTestingController`. Le projet se construit avec npm et Angular CLI. Voir [les dépendances](package.json), [les options TypeScript](tsconfig.json), [le démarrage](src/main.ts) et [les fournisseurs Angular](src/app/app.config.ts).

### Disponibilité sur la branche backend

| État                             | Opérations Angular                                                                        | Conséquence pour l’intégration                                                                                                            |
| -------------------------------- | ----------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------- |
| Routes HTTP disponibles (2)      | `POST /api/auth/login`, `GET /api/public/stats`                                           | Corps, statuts et réponses comparés aux modèles de FastAPI. Les tests Angular simulent le transport HTTP.                                 |
| Lectures internes uniquement (2) | `GET /api/admin/stats`, `GET /api/admin/logs`                                             | SQL et modèles compatibles avec les services Angular. Ajouter les routes et la vérification des sessions administrateur avant tout accès. |
| Routes absentes (2)              | `POST /api/auth/logout`, `GET /api/me/activity`                                           | La révocation existe en Python. L’activité par IP reste à développer.                                                                     |
| Gestion absente (24)             | Listes, domaines et imports (9), exceptions (4), groupes et associations (7), clients (4) | Les formats de la section 4 sont des cibles d’intégration. Aucun modèle HTTP FastAPI ne les valide actuellement.                          |

FastAPI publie aussi deux sondes sans appel Angular. `GET /api/health/live` renvoie `200` et `{"status":"ok"}`. `GET /api/health/ready` renvoie `200` et `{"status":"ready"}` après vérification de PostgreSQL, ou `503`. Les chemins `/api/docs` et `/api/openapi.json` sont réservés au développement du backend.

**Conséquence immédiate** — En production, la connexion peut réussir puis le tableau de bord échouer avec `404`. La déconnexion ferme la session dans le navigateur sans pouvoir révoquer le jeton à distance. Ces deux parcours nécessitent encore un raccordement côté FastAPI.

### Fonctionnalités et dépendances

| Écran Angular        | État côté frontend                                                                                                                  | Dépendance attendue                                             |
| -------------------- | ----------------------------------------------------------------------------------------------------------------------------------- | --------------------------------------------------------------- |
| `/` et page 404      | Accueil, navigation publique responsive, thèmes clair et sombre, gestion des URL inconnues                                          | Aucune                                                          |
| `/stats`             | Agrégats publics, répartition autorisées/bloquées et actualisation                                                                  | Statistiques globales anonymes                                  |
| `/me`                | IP détectée, groupe, mode, compteurs, historique, recherche, filtre et pagination locale                                            | Profil et activité limités à l’IP source                        |
| `/login` et `/admin` | Validation, connexion, navigation protégée, barre latérale, expiration et déconnexion                                               | Ouverture et révocation de session                              |
| `/admin/dashboard`   | Indicateurs, évolution sur 24 h, domaines bloqués, clients actifs et dernières requêtes                                             | Un instantané administrateur                                    |
| `/admin/logs`        | Journaux en lecture seule, filtres, tri, pagination, actualisation et export CSV de la page                                         | Requêtes paginées et filtrées côté serveur                      |
| `/admin/lists`       | Recherche et filtres, création, modification, activation, suppression, consultation des domaines, ajout, retrait et import confirmé | Listes, domaines paginés, aperçu et remplacement transactionnel |
| `/admin/exceptions`  | Tableau, recherche, filtres, ajout, modification et suppression confirmée                                                           | Exceptions globales ou ciblées et catalogue des blacklists      |
| `/admin/groups`      | Recherche, filtrage, création, modification, suppression, choix du groupe par défaut et associations multiples                      | Groupes, catalogue des listes et associations                   |
| `/admin/clients`     | Recherche, filtre par groupe, création, modification, affectation, suppression confirmée et contrôle des adresses IP                | Clients enregistrés et groupes existants                        |

Les [routes publiques](src/app/app.routes.ts), le [menu administrateur](src/app/features/admin/admin-layout.ts) et les [routes administrateur](src/app/features/admin/admin.routes.ts) décrivent la navigation. Le détail des domaines reste dans `/admin/lists`. Les associations créées par import sont aussi visibles dans `/admin/groups`.

### Choisir le mode de vérification

Commandes à exécuter dans `webapp/frontend`.

| Configuration | Commande                                | Connexion et déconnexion | `/stats` et `/me` | `/admin/dashboard` | `/admin/logs`, `/admin/lists`, `/admin/exceptions`, `/admin/groups` et `/admin/clients` |
| ------------- | --------------------------------------- | ------------------------ | ----------------- | ------------------ | --------------------------------------------------------------------------------------- |
| `development` | `npm.cmd start`                         | Simulées                 | HTTP              | Simulé             | Indisponible avec la session simulée                                                    |
| `demo`        | `npm.cmd start -- --configuration demo` | Simulées                 | Simulées          | Simulé             | Simulés                                                                                 |
| `production`  | `npm.cmd run build`                     | HTTP                     | HTTP              | HTTP               | HTTP                                                                                    |

En développement, une connexion réussie ne valide donc pas FastAPI. Pour déployer, utiliser exclusivement la sortie `dist/frontend/browser` d’une compilation de production. Une erreur HTTP ne déclenche aucun repli sur des données de démonstration.

Les remplacements de fichiers isolent les données fictives dans [le fournisseur d’authentification](src/app/core/auth/auth.provider.development.ts), [le fournisseur du tableau de bord](src/app/features/admin/dashboard/admin-stats.provider.demo.ts), [le fournisseur des journaux](src/app/features/admin/logs/admin-logs.provider.demo.ts), [le fournisseur des listes](src/app/features/admin/lists/admin-lists.provider.demo.ts), [le fournisseur des exceptions](src/app/features/admin/exceptions/admin-exceptions.provider.demo.ts), [le fournisseur des groupes](src/app/features/admin/groups/admin-groups.provider.demo.ts), [le fournisseur des clients](src/app/features/admin/clients/admin-clients.provider.demo.ts), [le service des statistiques publiques](src/app/features/public/stats/public-stats.service.demo.ts) et [le service d’activité](src/app/features/public/my-activity/my-activity.service.demo.ts). Les composants et leurs modèles HTML affichent les valeurs reçues et l’indication du mode actif.

Le mode se choisit à la compilation dans [angular.json](angular.json). `development` est le mode par défaut de `ng serve`. Sa session locale permet de naviguer, mais `adminToken()` ne fournit aucun jeton aux services HTTP. Les journaux, les listes, les exceptions, les groupes et les clients s’arrêtent avant l’envoi. En `demo`, les modifications des listes, des exceptions, des groupes et des clients restent en mémoire et disparaissent à la déconnexion ou au rechargement. Les écrans Listes, Exceptions, Groupes et Clients partagent le même catalogue. Supprimer une blacklist retire ses exceptions spécifiques au prochain chargement.

## 2. Contrat des opérations appelées par Angular

| Méthode et chemin                                                                                   | Appelant                     | Entrée                                              | Succès attendu                                       |
| --------------------------------------------------------------------------------------------------- | ---------------------------- | --------------------------------------------------- | ---------------------------------------------------- |
| [`POST /api/auth/login`](#post-apiauthlogin)                                                        | Connexion administrateur     | JSON `username`, `password`                         | `200` avec identité et jeton                         |
| [`POST /api/auth/logout`](#post-apiauthlogout)                                                      | Déconnexion administrateur   | En-tête `Authorization: Bearer <jeton>`             | `204` sans corps                                     |
| [`GET /api/public/stats`](#get-apipublicstats)                                                      | Statistiques globales        | Aucune                                              | `200` avec agrégats, même sans trafic                |
| [`GET /api/me/activity`](#get-apimeactivity)                                                        | Mon activité                 | Aucune, IP déterminée par le serveur                | `200` avec profil, compteurs et historique ou `204`  |
| [`GET /api/admin/stats`](#get-apiadminstats)                                                        | Tableau de bord              | En-tête `Authorization: Bearer <jeton>`             | `200` avec compteurs, série, classements et requêtes |
| [`GET /api/admin/logs`](#get-apiadminlogs)                                                          | Journaux DNS                 | Jeton Bearer, pagination, ordre et filtres          | `200` avec `total` et `items`                        |
| [`GET /api/admin/lists`](#get-apiadminlists)                                                        | Listes de filtrage           | Jeton Bearer                                        | `200` avec un tableau de listes                      |
| [`POST /api/admin/lists`](#post-apiadminlists)                                                      | Création d’une liste         | Jeton Bearer et JSON                                | `201` avec la liste créée                            |
| [`PATCH /api/admin/lists/{id}`](#patch-apiadminlistsid)                                             | Modification ou activation   | Jeton Bearer, identifiant et JSON                   | `200` avec la liste mise à jour                      |
| [`DELETE /api/admin/lists/{id}`](#delete-apiadminlistsid)                                           | Suppression d’une liste      | Jeton Bearer et identifiant                         | `204` sans corps                                     |
| [`GET /api/admin/lists/{id}/domains`](#get-apiadminlistsiddomains)                                  | Domaines de la liste         | Jeton Bearer, `offset`, `limit`, `q` facultatif     | `200` avec `total` et `items`                        |
| [`POST /api/admin/lists/{id}/domains`](#post-apiadminlistsiddomains)                                | Ajout d’un domaine           | Jeton Bearer et JSON `domain`                       | `201` avec la liste mise à jour                      |
| [`DELETE /api/admin/lists/{id}/domains/{domain_id}`](#delete-apiadminlistsiddomainsdomain_id)       | Retrait d’un domaine         | Jeton Bearer et identifiants                        | `200` avec la liste mise à jour                      |
| [`POST /api/admin/lists/{id}/import/preview`](#post-apiadminlistsidimportpreview)                   | Aperçu d’import              | Jeton Bearer, fichier et type                       | `200` avec bilan, échantillon, erreurs et groupes    |
| [`POST /api/admin/lists/{id}/import`](#post-apiadminlistsidimport)                                  | Remplacement confirmé        | Jeton Bearer, fichier, type, groupe et confirmation | `200` avec la liste mise à jour                      |
| [`GET /api/admin/exceptions`](#get-apiadminexceptions)                                              | Exceptions                   | Jeton Bearer                                        | `200` avec un tableau d’exceptions                   |
| [`POST /api/admin/exceptions`](#post-apiadminexceptions)                                            | Création d’une exception     | Jeton Bearer et JSON                                | `201` avec l’exception créée                         |
| [`PATCH /api/admin/exceptions/{id}`](#patch-apiadminexceptionsid)                                   | Modification d’une exception | Jeton Bearer, identifiant et JSON partiel           | `200` avec l’exception modifiée                      |
| [`DELETE /api/admin/exceptions/{id}`](#delete-apiadminexceptionsid)                                 | Suppression d’une exception  | Jeton Bearer et identifiant                         | `204` sans corps                                     |
| [`GET /api/admin/groups`](#get-apiadmingroups)                                                      | Groupes de filtrage          | Jeton Bearer                                        | `200` avec un tableau de groupes                     |
| [`POST /api/admin/groups`](#post-apiadmingroups)                                                    | Création de groupe           | Jeton Bearer et JSON                                | `201` avec le groupe créé                            |
| [`PATCH /api/admin/groups/{id}`](#patch-apiadmingroupsid)                                           | Modification ou promotion    | Jeton Bearer, identifiant et JSON partiel           | `200` avec le groupe modifié                         |
| [`DELETE /api/admin/groups/{id}`](#delete-apiadmingroupsid)                                         | Suppression de groupe        | Jeton Bearer et identifiant                         | `204` sans corps                                     |
| [`GET /api/admin/groups/{group_id}/lists`](#get-apiadmingroupsgroup_idlists)                        | Listes associées             | Jeton Bearer et identifiant du groupe               | `200` avec un tableau de listes                      |
| [`PUT /api/admin/groups/{group_id}/lists/{list_id}`](#put-apiadmingroupsgroup_idlistslist_id)       | Association d’une liste      | Jeton Bearer et deux identifiants                   | `204` sans corps                                     |
| [`DELETE /api/admin/groups/{group_id}/lists/{list_id}`](#delete-apiadmingroupsgroup_idlistslist_id) | Retrait d’une association    | Jeton Bearer et deux identifiants                   | `204` sans corps                                     |
| [`GET /api/admin/clients`](#get-apiadminclients)                                                    | Clients enregistrés          | Jeton Bearer                                        | `200` avec un tableau de clients                     |
| [`POST /api/admin/clients`](#post-apiadminclients)                                                  | Création de client           | Jeton Bearer et JSON                                | `201` avec le client créé                            |
| [`PATCH /api/admin/clients/{id}`](#patch-apiadminclientsid)                                         | Modification ou affectation  | Jeton Bearer, identifiant et JSON partiel           | `200` avec le client modifié                         |
| [`DELETE /api/admin/clients/{id}`](#delete-apiadminclientsid)                                       | Suppression de client        | Jeton Bearer et identifiant                         | `204` sans corps                                     |

Seuls les journaux et la consultation des domaines utilisent des paramètres de requête. Les statistiques publiques et l’activité personnelle sont accessibles sans session administrateur. Angular transmet le jeton pour les routes `/api/admin/` et la déconnexion.

### Conventions communes

- Les chemins sont relatifs à la même origine, sans barre finale. Chaque identifiant entre accolades est un paramètre de chemin **obligatoire**. Sauf indication contraire, aucun paramètre de requête ni aucun corps n’est envoyé. Pour les requêtes sans corps, ne pas sérialiser `null` ni `{}`.
- Les corps JSON utilisent `application/json` en UTF-8. Les deux appels d’import utilisent `multipart/form-data` en entrée et du JSON en sortie. Une réponse `204` ne contient aucun corps.
- **Accès administrateur** — Toutes les opérations sous `/api/admin/` exigent `Authorization: Bearer <access_token>` et le rôle exact `ADMIN`. Les contrôles sont à effectuer par FastAPI avant toute lecture ou écriture.
- Les champs des objets sont obligatoires sauf mention « facultatif » ou règle particulière de mise à jour. Un champ nullable doit être présent même si sa valeur est `null`. Les énumérations sont des chaînes sensibles à la casse. Ne pas envelopper les objets ou tableaux de réponse dans un champ supplémentaire.
- Les paramètres d’URL sont transmis sous forme de texte. Dans le JSON, envoyer de vrais nombres et booléens. Les dates s’échangent sous forme de chaînes ISO 8601 avec fuseau, de préférence en UTC (`2026-12-26T10:14:22Z`). L’affichage est local.
- Les **erreurs communes** sont `401` pour une session requise absente, invalide ou expirée, `403` pour un rôle insuffisant, `422` pour des paramètres ou un corps invalides et `5xx` pour une erreur du serveur. Les cas propres à chaque opération figurent dans sa fiche. Voir la section 5 pour le format et les réactions du portail.

| Type utilisé ci-dessous   | Représentation à fournir                                                                                                                                          |
| ------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Identifiant               | Entier JSON de 1 à 9 007 199 254 740 991. Les colonnes PostgreSQL sont des `BIGINT`. Toute valeur plus grande impose un changement coordonné des modèles Angular. |
| Compteur                  | Entier JSON compris entre 0 et la même borne supérieure.                                                                                                          |
| IP                        | Chaîne IPv4 ou IPv6 canonique sans masque. Pour les colonnes `INET`, utiliser une représentation d’adresse hôte.                                                  |
| Mode, type de liste       | Chaîne `blacklist` ou `whitelist`.                                                                                                                                |
| Décision DNS              | Chaîne `ALLOWED` ou `BLOCKED`.                                                                                                                                    |
| Nom de domaine enregistré | Chaîne ASCII normalisée selon les règles d’import de la section 4. Les journaux relatent les noms effectivement observés.                                         |

**Pagination côté serveur** — Pour les journaux et les domaines, calculer `total` après application des filtres et avant découpage. Angular attend exactement `min(10, max(0, total - offset))` éléments dans `items`, avec des identifiants distincts. Faire les deux lectures sur un état cohérent. Si une page après la première est devenue vide, le client redemande une fois la première page.

## 3. Session, statistiques, activité et journaux

### POST /api/auth/login

[Service HTTP](src/app/core/auth/auth-api.ts) · [Validation de la session](src/app/core/auth/auth.service.ts) · [Formulaire](src/app/features/public/login/login.ts)

**Implémenté** dans `app/auth/routes.py`. FastAPI refuse les propriétés supplémentaires. Ouvrir une session administrateur. Accès public, aucun paramètre d’URL ni en-tête d’autorisation. Le corps JSON contient les deux chaînes obligatoires `username` et `password`. Les valeurs entre chevrons sont à substituer uniquement lors des essais.

```json
{
  "username": "operateur",
  "password": "<mot-de-passe-de-test>"
}
```

Le [contrôle Angular](src/app/core/auth/login-credentials.ts) reprend `app/auth/usernames.py` et `app/auth/models.py`. Retirer les espaces externes de `username`, vérifier **avant conversion** le motif ASCII `^[a-zA-Z0-9._-]{3,64}$`, puis convertir en minuscules. Le mot de passe est transmis sans transformation, espaces compris. La connexion accepte entre 8 et 128 unités UTF-16. Le minimum de 15 points de code imposé à la création d’un compte par la CLI est une règle distincte.

**Réponse · 200 OK**

```json
{
  "username": "operateur",
  "role": "ADMIN",
  "token_type": "Bearer",
  "access_token": "<jeton-fictif>",
  "expires_in": 900
}
```

Les cinq champs sont obligatoires. FastAPI renvoie l’identifiant normalisé, le rôle exact `ADMIN`, le type `Bearer`, un jeton opaque de 43 caractères de l’alphabet `[A-Za-z0-9_-]` et `expires_in: 900`. Le marqueur de l’exemple remplace le jeton. L’échéance est fixée en base à la création de la session. Le minuteur Angular part de la réception et ne prolonge pas la validité réelle. Une réponse de connexion porte `Cache-Control: no-store`.

**Compatibilité** — Angular vérifie le rôle, le type, les champs non vides et une durée entière de 1 à 86 400 secondes. Le client traite le jeton comme une valeur opaque et ne dépend pas de sa longueur. Il le conserve uniquement en mémoire dans l’onglet, sans renouvellement. Un rechargement exige une nouvelle connexion.

**Erreurs de connexion** — Le corps contient `detail` sous forme de chaîne. Angular traduit le statut sans afficher cette chaîne. Les identifiants refusés donnent `401`, un corps invalide donne `422` avec `{"detail":"Corps de connexion invalide."}`, un service indisponible donne `503` et une erreur interne donne `500`. La route ne déclare pas de `403` à la connexion. Le portail traite aussi ce statut comme un refus.

**Limitation** — Cinq tentatives par identifiant normalisé sur 60 secondes glissantes, succès compris, par processus FastAPI. Un nouvel identifiant peut également être limité si les 1 024 compteurs sont occupés. La réponse `429` fournit `Retry-After` en secondes entières positives, arrondies par excès.

```http
HTTP/1.1 429 Too Many Requests
Retry-After: 56
Cache-Control: no-store
Content-Type: application/json

{"detail":"Trop de tentatives."}
```

Le formulaire affiche le temps restant et bloque aussi la soumission par clavier. Une date HTTP standard future est acceptée si un mandataire la fournit. Sans délai exploitable, le portail invite à patienter sans imposer une durée arbitraire. Aucun renvoi automatique. Le décompte est local à l’écran et le serveur reste responsable de la limitation.

### POST /api/auth/logout

**Route absente**. La fonction `revoke_session` existe dans `app/auth/sessions.py`. Fermer la session administrateur courante. Aucun paramètre d’URL. Le client envoie `Authorization: Bearer <access_token>` sans corps. Le serveur doit révoquer le jeton. **Réponse proposée · 204 No Content**, sans JSON. Confirmer le comportement si le jeton est déjà révoqué ou expiré.

Angular ferme la session locale immédiatement, même en cas d’erreur réseau. Dans ce cas, la révocation serveur reste à confirmer. Un rechargement ou une expiration locale ne déclenche pas cette requête. Les futurs contrôles d’administration devront vérifier l’autorisation côté serveur à chaque requête, indépendamment des guards Angular. Voir les [recommandations OWASP pour les API REST](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).

```http
POST /api/auth/logout
Authorization: Bearer <access_token>
```

**Erreurs** — Prévoir `401` pour un jeton invalide, `403` en cas de refus et `5xx` si la révocation échoue. L’interface ne réessaie pas automatiquement.

### Règles communes aux trois réponses statistiques

Les compteurs sont des entiers JSON de 0 à 9 007 199 254 740 991, sans guillemets. `total = allowed + blocked`. Les décisions `ALLOWED` et `BLOCKED` sont comptées avant la résolution DNS. Dans `app/stats/schema.py`, le modèle partagé par les statistiques publiques et le tableau de bord calcule `block_rate = 100 × blocked / total`, arrondi au centième avec les égalités vers le haut. Ce champ est omis pour un trafic nul. Angular recalcule la proportion à partir des volumes. Les deux vues affichent jusqu’à deux décimales et distinguent les taux extrêmes non nuls qui seraient arrondis à 0 % ou à 100 %.

**Période** — Les requêtes publiques et administratives couvrent exactement les 24 heures écoulées sur l’intervalle `[T − 24 h, T[`. PostgreSQL fixe `T` au début de la transaction. La configuration est lue au même instant, sans restriction de période. L’heure d’actualisation affichée est celle de réception par le navigateur. Aucun appel de statistiques ne transmet de période. La fenêtre de l’activité personnelle reste à convenir indépendamment.

### GET /api/public/stats

[Service](src/app/features/public/stats/public-stats.service.ts) · [Modèle et contrôles](src/app/features/public/stats/public-stats.model.ts)

**Implémenté** dans `app/stats/routes.py`. Accès public, sans paramètres, corps ni jeton. **Réponse · 200 OK** avec `Cache-Control: no-store`.

```json
{
  "total": 2000,
  "allowed": 1750,
  "blocked": 250,
  "block_rate": 12.5,
  "active_lists": 4,
  "total_domains": 64200
}
```

Les cinq compteurs sont requis. Dans `app/stats/queries.py`, `active_lists` compte toutes les listes activées, noires ou blanches, y compris les listes vides ou sans groupe. `total_domains` compte les noms de domaine distincts présents dans ces listes. Un nom présent plusieurs fois compte une seule fois. Les exceptions ne sont pas déduites. Ce nombre ne mesure donc ni les domaines consultés ni les blocages effectifs.

**Confidentialité.** L’API publique doit retourner uniquement ces agrégats. Exclure les IP, journaux, noms de domaines et classements `top_allowed` ou `top_blocked`. Angular ignore les champs supplémentaires, mais ils resteraient visibles dans la réponse réseau. Utiliser un [modèle de réponse FastAPI](https://fastapi.tiangolo.com/tutorial/response-model/) dédié.

**Sans trafic** — La route répond `200` avec les compteurs de configuration et sans `block_rate`.

```json
{ "total": 0, "allowed": 0, "blocked": 0, "active_lists": 4, "total_domains": 64200 }
```

**Erreurs** — `503` si la lecture est indisponible, `500` en cas d’erreur interne. Angular conserve les derniers agrégats valides sur échec de l’actualisation. Il tolère également `204` ou `null` pour une absence de données, réponses que la route actuelle ne produit pas.

### GET /api/me/activity

[Service](src/app/features/public/my-activity/my-activity.service.ts) · [Modèle et contrôles](src/app/features/public/my-activity/activity.model.ts) · [Recherche et pagination](src/app/features/public/my-activity/activity-history.ts)

**Route absente**. Le modèle reste à convenir avec FastAPI. Fournir le profil et l’activité de la source HTTP. Accès sans session administrateur, sans paramètre ni corps. Le navigateur ne fournit aucun sélecteur d’appareil. Les filtres de domaine et de décision et la pagination de 10 lignes sont locaux. Aucun `ip`, `client_ip`, `limit`, `offset` ou `page` n’est envoyé. **Réponse proposée · 200 OK**

```json
{
  "client_ip": "192.0.2.17",
  "group_name": "Personnel",
  "group_mode": "blacklist",
  "total": 24,
  "allowed": 18,
  "blocked": 6,
  "block_rate": 25,
  "logs": [
    {
      "timestamp": "2026-12-26T10:14:22Z",
      "domain": "portail.example",
      "qtype": "AAAA",
      "action": "ALLOWED"
    },
    {
      "timestamp": "2026-12-26T10:13:52Z",
      "domain": "publicite.example",
      "qtype": "A",
      "action": "BLOCKED"
    }
  ]
}
```

| Champ                           | Règle                                                                                                                                                                               |
| ------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `client_ip`                     | Chaîne non vide. Prévoir une adresse IPv4 ou IPv6 canonique sans masque.                                                                                                            |
| `group_name`, `group_mode`      | Nom non vide et mode exact `blacklist` ou `whitelist`. Pour une IP sans affectation, confirmer l’utilisation du groupe par défaut comme dans [le proxy DNS](../../dns-proxy/db.py). |
| `total`, `allowed`, `blocked`   | Compteurs de cette seule IP sur la période convenue. Ils restent indépendants des filtres d’affichage.                                                                              |
| `logs`                          | Tableau obligatoire, éventuellement vide. Sa longueur ne dépasse pas `total`. L’exemple montre deux lignes récentes sur 24 requêtes.                                                |
| `logs[].timestamp`              | Chaîne de date lisible par Angular. Format proposé ISO 8601 en UTC avec suffixe `Z`. Affichage en heure locale, du plus récent au plus ancien.                                      |
| `logs[].domain`, `logs[].qtype` | Chaînes non vides. Le type DNS peut notamment être `A`, `AAAA`, `MX` ou `HTTPS`.                                                                                                    |
| `logs[].action`                 | Valeur exacte `ALLOWED` ou `BLOCKED`.                                                                                                                                               |
| `logs[].client_ip`              | Facultatif et redondant. S’il existe, chaque texte doit être identique à `client_ip` en tête de réponse, sinon Angular rejette toute la réponse.                                    |

La démonstration conserve au maximum 100 requêtes récentes. Le service HTTP accepte la liste reçue sans imposer cette limite. La recherche porte donc uniquement sur les lignes renvoyées. Une pagination côté serveur ferait évoluer ce contrat.

**Source des données** — Déterminer le groupe actuel par égalité entre l’IP observée et `clients.ip_address`, puis par `clients.group_id`. À défaut de client, prendre le groupe avec `is_default = true`. Restreindre les compteurs et les lignes de `query_logs` à cette même IP avant de répondre. Le profil courant peut différer du groupe historique d’une requête.

**Absence et erreurs** — Préférer `200` avec le profil, des zéros et `logs: []` pour une IP connue sans trafic. Réserver `204` à l’absence d’instantané, `403` à une source impossible à isoler et `5xx` à une panne. Angular retire l’activité précédente sur erreur. Voir la section 7 pour le traitement des IP partagées.

### GET /api/admin/stats

[Service HTTP](src/app/features/admin/dashboard/admin-stats.service.ts) · [Modèle et contrôles](src/app/features/admin/dashboard/admin-stats.model.ts) · [Tableau de bord](src/app/features/admin/dashboard/dashboard.ts)

**Lecture interne** — `app/admin/dashboard.py` et `app/admin/schema.py` sont présents. Aucun routeur HTTP n’expose encore ces résultats. Le tableau de bord demande un seul instantané à l’ouverture puis à chaque actualisation. L’en-tête `Authorization: Bearer <access_token>` est obligatoire. Aucun paramètre ni corps. FastAPI doit vérifier la session et le rôle `ADMIN` avant de renvoyer les adresses des clients, les domaines ou les requêtes. Le tableau de bord n’appelle pas `/api/admin/logs`.

**Réponse HTTP attendue · 200 OK**. Exemple pour un relevé du 26 décembre à 11 h UTC. Les 22 premières tranches ne contiennent aucun trafic.

```json
{
  "total": 40,
  "allowed": 30,
  "blocked": 10,
  "block_rate": 25,
  "total_clients": 16,
  "total_groups": 3,
  "active_lists": 8,
  "timeline": [
    { "timestamp": "2026-12-25T11:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T12:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T13:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T14:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T15:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T16:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T17:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T18:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T19:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T20:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T21:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T22:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-25T23:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T00:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T01:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T02:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T03:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T04:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T05:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T06:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T07:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T08:00:00Z", "allowed": 0, "blocked": 0 },
    { "timestamp": "2026-12-26T09:00:00Z", "allowed": 10, "blocked": 4 },
    { "timestamp": "2026-12-26T10:00:00Z", "allowed": 20, "blocked": 6 }
  ],
  "top_blocked": [
    { "domain": "traceur.example", "hits": 9 },
    { "domain": "pub.example", "hits": 1 }
  ],
  "top_clients": [
    { "client_ip": "192.0.2.2", "total": 29, "blocked": 8 },
    { "client_ip": "192.0.2.1", "total": 11, "blocked": 2 }
  ],
  "recent_queries": [
    {
      "timestamp": "2026-12-26T10:32:10Z",
      "client_ip": "192.0.2.2",
      "domain": "pub.example",
      "qtype": "A",
      "action": "BLOCKED"
    },
    {
      "timestamp": "2026-12-26T10:20:30Z",
      "client_ip": "192.0.2.1",
      "domain": "cours.example",
      "qtype": "AAAA",
      "action": "ALLOWED"
    }
  ]
}
```

Tous les champs sont requis, sauf `block_rate` omis lorsque `total` vaut zéro. Les horodatages du modèle interne sont en UTC. Le portail les affiche en heure locale.

| Champ                                           | Calcul interne vérifié                                                                                                                                                                                  |
| ----------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `total`, `allowed`, `blocked`                   | Requêtes de tout le réseau sur la même période que le graphique et les classements.                                                                                                                     |
| `total_clients`, `total_groups`, `active_lists` | Configuration au moment de la lecture. Compter les clients enregistrés, les groupes y compris le groupe par défaut et les listes activées.                                                              |
| `timeline`                                      | Exactement 24 tranches consécutives de 60 minutes, y compris sans trafic. Chaque `timestamp` marque le début inclus de la tranche. Les sommes doivent correspondre aux agrégats.                        |
| `top_blocked`                                   | Au plus cinq domaines par nombre décroissant de blocages (`hits`), puis nom croissant. Le domaine racine vide est représenté par `.`.                                                                   |
| `top_clients`                                   | Au plus cinq adresses IP observées, même sans fiche, par nombre décroissant de requêtes (`total`) puis adresse croissante selon PostgreSQL `INET`. `blocked` est le sous-ensemble bloqué pour cette IP. |
| `recent_queries`                                | Au plus cinq requêtes, par date puis identifiant décroissants. Même format que `logs` de `/api/me/activity`, avec `client_ip` obligatoire.                                                              |

Sans trafic, conserver la configuration et fournir 24 tranches à zéro. Les deux classements et les requêtes récentes sont alors vides. Angular affiche « — » pour le taux. Pour compatibilité, le convertisseur tolère une série plus courte ou absente sous forme de tableau vide et limite les classements et l’historique à cinq lignes.

**Types et contraintes supplémentaires** — Les six compteurs de premier niveau et les champs numériques des tableaux sont des entiers. Chaque `timeline[]` contient une date `timestamp` et les compteurs `allowed`, `blocked`. Deux tranches successives doivent être espacées exactement de 3 600 000 ms après tri. Pour une fenêtre glissante de 24 h, la première tranche commence à T − 24 h, même si T ne tombe pas à une heure ronde.

- `top_blocked[]` contient `domain` (chaîne non vide) et `hits` (de 1 au nombre global de blocages).
- `top_clients[]` contient `client_ip` (IP), `total` (de 1 au total global) et `blocked` (de 0 au total de cette IP). Les nombres autorisés et bloqués par IP ne peuvent dépasser les volumes globaux correspondants.
- La longueur de `recent_queries` ne dépasse pas `total`. Les champs `client_ip`, `domain`, `qtype`, `timestamp` et `action` sont obligatoires. Les classements portent sur les IP observées dans les journaux, y compris les clients sans fiche dans `clients`.

**Erreurs** — `401`, `403`, `5xx`. Une série incohérente entraîne le rejet de tout l’instantané.

### GET /api/admin/logs

[Service HTTP](src/app/features/admin/logs/admin-logs.service.ts) · [Modèles et contrôles](src/app/features/admin/logs/admin-logs.model.ts) · [Page Angular](src/app/features/admin/logs/admin-logs.ts)

**Lecture interne** — `app/admin/logs.py` et `app/admin/schema.py` fournissent les modèles et la lecture SQL. La route HTTP et son contrôle d’accès restent à développer. Lecture seule, sans corps, avec `Authorization: Bearer <access_token>`. FastAPI devra vérifier à chaque lecture la validité du jeton et le rôle `ADMIN` avant de calculer le total ou de retourner les entrées. Ne pas exposer les journaux aux routes publiques. Le [schéma PostgreSQL](../../database/migrations/001_initial_schema.sql) attribue au rôle `dns_backend` le droit de lecture sur `query_logs`.

**Paramètres de requête** — `limit` et `offset` sont des entiers et `order` une chaîne. Ces trois paramètres sont obligatoires dans `LogsQuery` et toujours fournis par Angular. Les autres paramètres sont des chaînes facultatives.

| Paramètre    | Valeur transmise                                                                                                                                                                |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `limit`      | Taille fixée à 10 dans Angular et dans le modèle interne. Toute autre valeur est refusée.                                                                                       |
| `offset`     | Nombre de lignes à ignorer après filtrage, à partir de 0.                                                                                                                       |
| `order`      | `desc` par défaut, `asc` pour les plus anciennes en premier. Trier par `timestamp`, puis par `id` dans le même sens en cas d’égalité.                                           |
| `ip`         | Facultatif. Fragment littéral d’une adresse IPv4 ou IPv6 dans sa représentation textuelle sans masque.                                                                          |
| `domain`     | Facultatif. Fragment littéral du domaine.                                                                                                                                       |
| `group_name` | Facultatif. Fragment littéral du nom de groupe au moment de la requête.                                                                                                         |
| `action`     | Facultatif. Décision exacte `ALLOWED` ou `BLOCKED`.                                                                                                                             |
| `from`, `to` | Bornes facultatives ISO 8601 UTC. `from` inclus, `to` exclu. Le navigateur convertit le début du premier jour local et le début du lendemain du dernier jour local sélectionné. |

Angular omet les filtres vides. Le modèle interne refuse les fragments contenant un caractère nul et les bornes sans fuseau UTC. Si elles sont fournies ensemble, les bornes doivent vérifier `from < to`. Le domaine racine vide est représenté par `.`. Les filtres se cumulent avec un ET logique. La recherche de texte ignore la casse. Les caractères `%` et `_` doivent rester littéraux. Le serveur applique les filtres, compte les lignes correspondantes, trie, puis extrait la page. Angular attend 300 ms après la dernière saisie avant d’envoyer les critères. Un changement de filtre ou de tri ramène à la première page. L’actualisation conserve la page et les critères. Éviter de consigner les paramètres contenant des IP ou des domaines dans les journaux HTTP.

Exemple de lecture filtrée pour une journée UTC avec deux résultats.

```http
GET /api/admin/logs?limit=10&offset=0&order=desc&group_name=Personnel&from=2026-12-26T00:00:00.000Z&to=2026-12-27T00:00:00.000Z
Authorization: Bearer <access_token>
```

**Réponse proposée · 200 OK**

```json
{
  "total": 2,
  "items": [
    {
      "id": 42,
      "timestamp": "2026-12-26T10:13:52Z",
      "client_ip": "192.0.2.17",
      "domain": "publicite.example",
      "qtype": "A",
      "group_name": "Personnel",
      "action": "BLOCKED",
      "reason": "blacklist:Publicités",
      "matched_list_name": "Publicités"
    },
    {
      "id": 41,
      "timestamp": "2026-12-26T10:12:53Z",
      "client_ip": "2001:db8::17",
      "domain": "cours.example",
      "qtype": "AAAA",
      "group_name": "Personnel",
      "action": "ALLOWED",
      "reason": "allowed",
      "matched_list_name": null
    }
  ]
}
```

- `total` désigne le nombre de correspondances sur toutes les pages. `items` contient exactement les lignes de la page, au plus `limit`. Utiliser le même instantané pour le calcul du total et la lecture. Sans résultat, préférer `{"total":0,"items":[]}`. Une réponse `204` sans corps est aussi traitée comme vide. Si une page au-delà de la première disparaît, Angular redemande une fois la première page.
- Les neuf champs de chaque entrée sont obligatoires. `id` est un entier positif unique représentable exactement en JavaScript. Les autres champs sont des chaînes non vides, sauf `reason` qui peut être vide et `matched_list_name` qui peut être nul. Le nom de groupe et la liste proviennent des valeurs historiques de [la requête enregistrée par le proxy](../../dns-proxy/db.py).
- Pour une décision `ALLOWED`, Angular affiche « — » comme liste de blocage, même en présence d’une exception ou d’une liste blanche. Pour `BLOCKED`, il affiche `matched_list_name` ou, en l’absence de nom, « Hors liste blanche » pour `whitelist:not-allowed` et « Non renseignée » pour les autres motifs.
- Le service n’envoie pas de filtre `reason`. Les clés étrangères historiques `group_id` et `matched_list_id` peuvent être nulles. Lire `group_name` et `matched_list_name` dans `query_logs` pour éviter de perdre les noms après un renommage ou une suppression.

**Export CSV local.** Le [générateur CSV](src/app/features/admin/logs/logs-csv.ts) reprend les huit colonnes visibles, en séparant date et heure locales. Il exporte uniquement la page courante dans son ordre d’affichage, sans requête supplémentaire, identifiant interne, motif brut ou jeton. L’export utilise UTF-8 avec BOM, des points-virgules et des champs entre guillemets. Les guillemets internes sont doublés, les contrôles et sauts de ligne remplacés par des espaces et les débuts de formule neutralisés par une apostrophe. Tenir compte des [limites de ces protections dans les tableurs décrites par OWASP](https://owasp.org/www-community/attacks/CSV_Injection), en particulier après réenregistrement. Le fichier contient des IP et des domaines et doit rester réservé aux administrateurs.

**Erreurs** — `401`, `403`, `422` pour une pagination, un tri, une décision ou un intervalle invalide, `5xx` en cas d’échec de lecture. L’interface retire les lignes et désactive l’export.

## 4. Configuration du filtrage

[Listes](#get-apiadminlists) · [Exceptions](#exceptions-de-blacklist) · [Groupes](#groupes-de-filtrage) · [Associations](#associations-entre-groupes-et-listes) · [Clients IP](#clients-ip)

### Listes de filtrage

[Service HTTP](src/app/features/admin/lists/admin-lists.service.ts) · [Modèles et contrôles](src/app/features/admin/lists/admin-lists.model.ts) · [Formulaire](src/app/features/admin/lists/list-dialog.ts) · [Schéma PostgreSQL](../../database/migrations/001_initial_schema.sql)

Les quatre opérations exigent `Authorization: Bearer <access_token>` et un contrôle du rôle `ADMIN` par FastAPI. L’objet **Liste** retourné par le serveur contient les sept champs suivants. Les cinq champs modifiables sont `name`, `list_type`, `source_type`, `source_url` et `enabled`.

| Champ          | Règles proposées                                                                                                                                                                                                             |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`           | Identifiant généré par PostgreSQL, entier positif représentable exactement en JavaScript. Lecture seule.                                                                                                                     |
| `name`         | Chaîne non vide après suppression des espaces aux extrémités. Unicité dans toute la table `lists`. La comparaison distingue les majuscules des minuscules, comme la contrainte `UNIQUE` actuelle.                            |
| `list_type`    | Valeur exacte `blacklist` ou `whitelist`.                                                                                                                                                                                    |
| `source_type`  | Valeur exacte `local` ou `remote`. Valeur initiale `local`.                                                                                                                                                                  |
| `source_url`   | Chaîne ou `null` en base. Pour les écritures du formulaire, envoyer `null` en mode local et exiger une URL HTTP ou HTTPS absolue sans identifiants en mode distant. Cette règle supplémentaire est à confirmer côté FastAPI. |
| `enabled`      | Booléen, initialement `true`. Une liste activée doit encore être associée à un groupe compatible pour être utilisée par le proxy.                                                                                            |
| `domain_count` | Entier positif ou nul, calculé côté backend en comptant les lignes de `domains` par `list_id`, y compris zéro pour les listes vides. Lecture seule.                                                                          |

La table `lists` contient aussi `created_at` et `updated_at`. Ces horodatages sont gérés par le serveur. Le frontend ne les envoie pas. Le serveur doit maintenir `updated_at` à chaque modification. L’URL distante indique la provenance de la liste. Aucun téléchargement ni mécanisme de synchronisation périodique n’est implémenté par le portail. Les contraintes d’URL viennent du formulaire, la colonne SQL accepte du texte ou `NULL`.

### GET /api/admin/lists

Sans corps ni paramètres. La recherche par nom ou provenance affichée et les filtres par type et par état sont locaux. La provenance affiche « Locale » ou l’hôte de l’URL distante. Le formulaire de modification permet de consulter l’URL complète.

**Réponse proposée · 200 OK** avec le tableau complet, ou `[]` si aucune liste n’existe. Le client accepte aussi `204`.

```json
[
  {
    "id": 21,
    "name": "Campus",
    "list_type": "whitelist",
    "source_type": "local",
    "source_url": null,
    "enabled": true,
    "domain_count": 38
  },
  {
    "id": 22,
    "name": "Annonces",
    "list_type": "blacklist",
    "source_type": "remote",
    "source_url": "https://dns.example/ads.txt",
    "enabled": false,
    "domain_count": 1550
  }
]
```

Un `id` ou un `name` en double invalide le tableau. **Erreurs** — `401`, `403`, `5xx`.

### POST /api/admin/lists

Créer une liste. Sans paramètre d’URL. Les cinq champs modifiables sont obligatoires dans le JSON du formulaire. Le serveur génère l’identifiant et crée la liste vide sans l’associer automatiquement à un groupe.

```json
{
  "name": "Travail",
  "list_type": "blacklist",
  "source_type": "local",
  "source_url": null,
  "enabled": true
}
```

**Réponse proposée · 201 Created**

```json
{
  "id": 23,
  "name": "Travail",
  "list_type": "blacklist",
  "source_type": "local",
  "source_url": null,
  "enabled": true,
  "domain_count": 0
}
```

**Erreurs** — `401`, `403`, `409` pour un nom déjà pris, `422` pour des champs invalides ou une provenance incohérente.

### PATCH /api/admin/lists/{id}

Exemple sur `PATCH /api/admin/lists/23`. `id` est l’identifiant de la liste. Aucun paramètre de requête. Le corps JSON est obligatoire. Accepter au minimum les deux formes envoyées par Angular. Appliquer uniquement les champs présents et distinguer un champ absent de `source_url: null`. Le formulaire envoie les cinq champs modifiables ensemble. Une modification de provenance conserve les domaines existants.

```json
{
  "name": "Travail distant",
  "list_type": "blacklist",
  "source_type": "remote",
  "source_url": "https://filtres.example/travail.txt",
  "enabled": true
}
```

L’interrupteur d’état envoie uniquement un booléen explicite pour éviter de modifier les autres champs.

```json
{ "enabled": false }
```

**Réponse proposée · 200 OK** avec la liste complète après chaque écriture. Exemple après les deux modifications successives sur la liste 23.

```json
{
  "id": 23,
  "name": "Travail distant",
  "list_type": "blacklist",
  "source_type": "remote",
  "source_url": "https://filtres.example/travail.txt",
  "enabled": false,
  "domain_count": 0
}
```

**Erreurs** — `401`, `403`, `404` si la liste a disparu, `409` en cas de doublon ou de changement de type incompatible avec des groupes ou des exceptions existants, `422` pour un corps vide ou invalide. Le refus des changements incompatibles est à valider avec le backend.

### DELETE /api/admin/lists/{id}

Exemple sur `DELETE /api/admin/lists/23`. Supprimer la liste désignée par `id` après confirmation explicite dans le portail. Aucun paramètre de requête ni corps. **Réponse proposée · 204 No Content**, sans JSON. La suppression en cascade concerne les domaines, les exceptions liées à cette liste et les associations dans `group_lists`. Les groupes et exceptions globales sont conservés. PostgreSQL conserve également les journaux et l’historique des imports, avec mise à `NULL` des références à la liste supprimée.

La page attend la réussite de chaque écriture avant de modifier les lignes affichées. Les opérations échouées ne sont pas rejouées automatiquement. En mode `demo`, les modifications résident uniquement en mémoire et sont réinitialisées lors de la déconnexion ou du rechargement.

**Erreurs** — `401`, `403`, `404` si la liste n’existe plus, `422` pour un identifiant invalide.

### Domaines et imports de listes existantes

Les cinq opérations suivantes exigent le rôle `ADMIN` et le jeton Bearer. Interpréter `{id}` comme l’identifiant positif de la liste existante. Vérifier les droits et l’existence de la liste à chaque appel. L’identifiant `domains.id` désigne une ligne. Pour un retrait, vérifier aussi `domains.list_id`. Les règles de validation côté client sont dans [le modèle des domaines](src/app/features/admin/lists/domains/domains.model.ts) et [la boîte de dialogue d’import](src/app/features/admin/lists/domains/domain-import.ts).

### GET /api/admin/lists/{id}/domains

Sans corps. La recherche et la pagination s’effectuent côté serveur.

| Paramètre | Valeur envoyée                                                                                                                                              |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `limit`   | Entier obligatoire. `10` domaines par page.                                                                                                                 |
| `offset`  | Entier obligatoire. Nombre de domaines à sauter, à partir de `0`.                                                                                           |
| `q`       | Chaîne facultative. Sous-chaîne littérale du domaine normalisé, sans distinction de casse. Les espaces de début et de fin sont retirés. Champ omis si vide. |

**Réponse proposée · 200 OK** pour `/api/admin/lists/22/domains?limit=10&offset=0&q=ads`.

```json
{
  "total": 2,
  "items": [
    { "id": 76, "domain": "ads.example.com" },
    { "id": 77, "domain": "ads.example.org" }
  ]
}
```

`total` compte les résultats **après filtrage et avant pagination**. Trier par domaine ASCII croissant puis par identifiant. Fournir une page complète dans la limite des résultats restants. Si la position demandée dépasse les résultats, conserver le total et renvoyer `items: []`. Pour une liste vide, renvoyer `{"total":0,"items":[]}`. Une recherche ne change jamais le compteur global.

Chaque élément contient un `id` (identifiant) et un `domain` (chaîne canonique). Les deux doivent être uniques dans la page. Un corps JSON est attendu même pour une page vide. **Erreurs** — `401`, `403`, `404` pour une liste absente, `422` pour des paramètres invalides.

### POST /api/admin/lists/{id}/domains

Exemple sur `POST /api/admin/lists/22/domains`. Aucun paramètre de requête. Le corps JSON doit contenir `domain`, chaîne non vide représentant un seul nom. Angular effectue une prévalidation et transmet la saisie sans les espaces externes. Le serveur doit normaliser le nom comme le DNS Proxy et garantir l’unicité sur `(list_id, domain)`, y compris lors de deux ajouts simultanés.

```json
{ "domain": "Münich.Example." }
```

**Réponse proposée · 201 Created** avec l’objet liste complet, au même format que chaque élément de `GET /api/admin/lists`. Le nouveau domaine est stocké sous la forme `xn--mnich-kva.example`. Le même domaine peut exister dans une autre liste.

```json
{
  "id": 22,
  "name": "Annonces",
  "list_type": "blacklist",
  "source_type": "remote",
  "source_url": "https://dns.example/ads.txt",
  "enabled": false,
  "domain_count": 1551
}
```

**Erreurs** — `401`, `403`, `404` pour une liste absente, `409` pour un doublon après normalisation, `422` pour un nom invalide.

### DELETE /api/admin/lists/{id}/domains/{domain_id}

Exemple sur `DELETE /api/admin/lists/22/domains/76`. `domain_id` identifie la ligne de domaine et `id` la liste. Sans paramètre de requête ni corps. Après confirmation, supprimer uniquement la ligne de `domains` qui correspond aux deux identifiants. Renvoyer `404` si la ligne est absente ou appartient à une autre liste. Le retrait individuel du dernier domaine laisse la liste vide.

**Réponse proposée · 200 OK** avec l’objet liste complet. L’ajout et le retrait individuels conservent la provenance, l’état et les associations. Recalculer `domain_count` sur toute la liste. Angular actualise ensuite les domaines par `GET`.

```json
{
  "id": 22,
  "name": "Annonces",
  "list_type": "blacklist",
  "source_type": "remote",
  "source_url": "https://dns.example/ads.txt",
  "enabled": false,
  "domain_count": 1550
}
```

**Erreurs** — `401`, `403`, `404` pour un domaine ou une liste introuvable, `422` pour des identifiants invalides.

### POST /api/admin/lists/{id}/import/preview

Exemple sur `POST /api/admin/lists/22/import/preview`. Aucun paramètre de requête. Dès la sélection d’un fichier non vide, Angular envoie deux parties obligatoires en `multipart/form-data`, `file` (fichier original, octets) et `list_type` (texte `blacklist` ou `whitelist`). Le navigateur fixe le séparateur. Ne pas attendre de corps JSON. **L’aperçu ne modifie aucune donnée**, y compris l’historique des imports. Vérifier le type de la liste et fournir les groupes existants dont le mode correspond.

Règles issues de [l’importeur du DNS Proxy](../../dns-proxy/import_lists.py) et du [guide du dépôt](../../docs/dns-proxy-guide.md) à appliquer lors de l’analyse et du remplacement.

- Lire en UTF-8 strict, avec ou sans BOM. Retirer les commentaires à partir de `#`, ignorer les lignes vides, séparer les champs par espaces ou tabulations.
- Accepter les domaines simples et le format `hosts`. Si le premier champ est une IPv4 ou une IPv6, l’ignorer. Traiter tous les noms restants, y compris les alias. Une IP seule ne fournit aucun domaine.
- Pour chaque nom, supprimer les points finaux, encoder avec le codec IDNA du proxy, convertir en minuscules. Longueur maximale de 253 caractères ASCII et de 1 à 63 par label. Un label accepte les lettres ASCII minuscules, les chiffres et les tirets intérieurs. Un label unique est admis.
- Dédupliquer après normalisation et trier. Un fichier sans domaine ou contenant une erreur interdit tout remplacement. Les doublons sont comptés et ignorés. La simulation utilise le navigateur pour IDNA et peut différer du codec Python sur certains caractères.

Exemple de fichier `essai.txt` envoyé avec `list_type=blacklist`.

```text
0.0.0.0 ads.example.com
doubleclick.net
ADS.EXAMPLE.COM.
bad_domain.example
```

**Réponse proposée · 200 OK**, y compris pour un fichier analysé avec des erreurs. Chaque compteur est un entier. Les trois tableaux sont requis. Les groupes portent un identifiant `id` unique, un `name` non vide et un `mode` égal à `list_type`.

```json
{
  "valid_count": 2,
  "duplicate_count": 1,
  "error_count": 1,
  "sample": ["ads.example.com", "doubleclick.net"],
  "errors": [{ "line": 4, "code": "invalid_domain" }],
  "groups": [{ "id": 1, "name": "Default", "mode": "blacklist" }]
}
```

`valid_count` compte les noms valides uniques, `duplicate_count` les répétitions dans le fichier, `error_count` toutes les erreurs. Proposer les huit premiers noms dans `sample` et jusqu’à vingt erreurs dans `errors`, avec des lignes numérotées à partir de 1. Pour un UTF-8 illisible, renvoyer `{"line":null,"code":"invalid_encoding"}` et aucun domaine. Utiliser des tableaux vides en l’absence de valeurs. S’il n’y a aucun groupe compatible, renvoyer `groups: []` et bloquer la confirmation.

`sample` contient des chaînes normalisées, au moins une si `valid_count > 0`. Chaque erreur contient `code` (`invalid_domain` ou `invalid_encoding`) et `line` (entier positif ou `null` pour l’encodage). Fournir au moins une erreur si `error_count > 0`. L’importeur Python s’arrête à la première erreur. Le décompte détaillé de l’aperçu requiert une adaptation côté FastAPI.

**Erreurs HTTP** — `401`, `403`, `404` pour une liste absente, `409` pour un changement de type, `413` pour un fichier trop volumineux, `422` pour des parties manquantes ou invalides. Distinguer une requête irrecevable d’un fichier analysable avec des lignes en erreur.

### POST /api/admin/lists/{id}/import

Après un aperçu sans erreur contenant au moins un domaine, le choix du groupe et la confirmation explicite, renvoyer le **même fichier original** en `multipart/form-data`. Les quatre parties obligatoires sont `file` (octets), `list_type` (texte du type de liste), `group_id` (identifiant positif envoyé en texte) et `confirm_replace` (valeur `true` obligatoire). Le serveur doit refaire l’intégralité des contrôles sur le fichier et la base, indépendamment de l’aperçu. Refuser toute incohérence avant modification.

**Exemple** — `POST /api/admin/lists/22/import`, sans paramètre de requête ni corps JSON. Envoyer `file=essai.txt` avec le contenu corrigé ci-dessous, `list_type=blacklist`, `group_id=1` et `confirm_replace=true`. Toute correction nécessite un nouvel aperçu. Aucun échantillon, total ou nom de domaine calculé par Angular ne fait autorité.

```text
0.0.0.0 ads.example.com
doubleclick.net
ADS.EXAMPLE.COM.
```

Effectuer les opérations suivantes dans une seule transaction, conformément à [l’importeur](../../dns-proxy/import_lists.py) et au [schéma PostgreSQL](../../database/migrations/001_initial_schema.sql).

1. Vérifier la liste, son type et le mode du groupe sélectionné. Conserver l’identifiant de la liste.
2. Remplacer les domaines de cette seule liste. La rendre locale et active, effacer son URL distante et mettre à jour `updated_at`.
3. Associer le groupe dans `group_lists` sans doublon et conserver les autres associations.
4. Enregistrer dans `list_imports` l’identifiant de liste, le nom de fichier sans chemin et le nombre de domaines uniques importés. Annuler toute la transaction en cas d’erreur.

**Réponse proposée · 200 OK** après validation de la transaction. Angular affiche le nombre importé, synchronise la ligne des listes et recharge la première page sans filtre.

```json
{
  "id": 22,
  "name": "Annonces",
  "list_type": "blacklist",
  "source_type": "local",
  "source_url": null,
  "enabled": true,
  "domain_count": 2
}
```

En mode `demo` uniquement, [la simulation des domaines](src/app/features/admin/lists/domains/domains.demo.ts) lit le fichier localement et conserve les domaines en mémoire. Aucun transfert, changement PostgreSQL ou rechargement du DNS Proxy n’est effectué.

**Erreurs** — `401`, `403`, `404` si la liste a disparu, `409` en cas de changement de type ou de groupe depuis l’aperçu, `413` si le fichier est trop volumineux, `422` pour une confirmation absente ou fausse, un groupe invalide, un fichier vide ou un domaine refusé. Un échec serveur doit annuler la transaction. Un délai dépassé côté navigateur ne permet pas de déduire le résultat en base.

### Exceptions de blacklist

**Statut** — Les quatre appels sont codés côté [Angular](src/app/features/admin/exceptions/admin-exceptions.service.ts). La matrice `webapp/backend/docs/API_COMPATIBILITY.md` de `origin/feature/backend` au commit `4497c65` reprend ces opérations en phase 9. FastAPI ne les expose pas encore. Le format ci-dessous constitue la cible d’intégration.

**Accès** — Jeton Bearer et rôle `ADMIN` obligatoires pour chaque appel. Aucun paramètre de requête. Dans les chemins, `id` identifie une exception, pas une liste. Appliquer les erreurs communes `401`, `403` et `5xx` de la section 5.

**[Modèle Angular](src/app/features/admin/exceptions/admin-exceptions.model.ts)** — `id` est l’identifiant en lecture seule, `domain` une chaîne normalisée selon la section 4, `list_id` un identifiant de blacklist ou `null` pour une exception globale. Les trois propriétés sont obligatoires en réponse. Le schéma ne contient ni champ `enabled` ni association directe à un groupe dans `exceptions`.

Le [proxy](../../dns-proxy/db.py) compare le domaine et ses suffixes parents, sans le dernier label isolé pour un nom composé. Ainsi, `exemple.org` couvre `www.exemple.org`. Le proxy consulte les exceptions lorsqu’une blacklist active du groupe correspond. Une exception ciblée ne neutralise que sa propre blacklist. Une autre blacklist correspondante peut encore bloquer la requête. Une exception globale concerne toutes les blacklists. Le mode whitelist ignore les exceptions. L’unicité d’un domaine global repose sur l’index partiel `idx_exceptions_global_domain`. Pour une exception ciblée, l’unicité porte sur `(list_id, domain)`.

### GET /api/admin/exceptions

Lister toutes les exceptions globales et ciblées, par identifiant croissant. Le portail charge en parallèle `GET /api/admin/lists` pour associer les noms aux identifiants. Il filtre localement par domaine, nom de blacklist, portée et blacklist. Seules les listes de type `blacklist` sont proposées dans le formulaire, y compris les inactives. Une référence introuvable reste spécifique. Aucune conversion implicite vers une exception globale.

Exemple sans corps, `GET /api/admin/exceptions`. Réponse `200` avec un tableau d’exceptions. Renvoyer `[]` si la collection est vide. Angular refuse les identifiants et les couples domaine–portée en double.

```json
[
  { "id": 31, "domain": "portail.example", "list_id": null },
  { "id": 32, "domain": "cours.example", "list_id": 22 }
]
```

### POST /api/admin/exceptions

Créer une exception avec un corps JSON. Exiger `domain` et `list_id`, y compris un `null` explicite pour la portée globale. Vérifier la liste ciblée. Exemple de corps pour `POST /api/admin/exceptions`.

```json
{ "domain": "support.example", "list_id": 22 }
```

**Réponse · 201** — Exception créée après normalisation.

```json
{ "id": 33, "domain": "support.example", "list_id": 22 }
```

**Erreurs** — `404` si la liste est absente, `409` pour un doublon de même portée, `422` pour un domaine incorrect, une portée omise ou une whitelist ciblée.

### PATCH /api/admin/exceptions/{id}

Modifier le domaine ou la portée d’une exception. Angular envoie uniquement les champs modifiés dans le corps JSON, `domain`, `list_id` ou les deux. Un champ omis reste inchangé. Un `list_id` explicitement nul rend l’exception globale. Aucun appel n’est effectué si les deux valeurs normalisées sont inchangées. Exemple de passage à la portée globale avec `PATCH /api/admin/exceptions/33`.

```json
{ "list_id": null }
```

**Réponse · 200** — Exception modifiée.

```json
{ "id": 33, "domain": "support.example", "list_id": null }
```

**Erreurs** — `404` si l’exception ou la liste est absente, `409` pour un doublon après modification, `422` pour un corps invalide ou une cible incompatible.

### DELETE /api/admin/exceptions/{id}

Après confirmation dans le portail, supprimer uniquement l’exception indiquée. Exemple sans corps, `DELETE /api/admin/exceptions/33`. Réponse `204` sans JSON. Prévoir `404` si elle n’existe plus et `422` pour un identifiant invalide. Les domaines des listes restent inchangés.

### Groupes de filtrage

**Statut** — Les sept opérations du [service Angular](src/app/features/admin/groups/admin-groups.service.ts) reprennent la phase 9 de `webapp/backend/docs/API_COMPATIBILITY.md` sur `origin/feature/backend` (`4497c65`). Le backend les classe encore comme proposées. Les formats ci-dessous reprennent le contrat référencé par cette matrice et restent à valider avec FastAPI.

**Accès** — Jeton Bearer et rôle `ADMIN` sur chaque opération. Erreurs communes de la section 5. Aucun paramètre de requête. Chaque identifiant de chemin est obligatoire. Les `GET`, `PUT` et `DELETE` sont sans corps. Les `POST` et `PATCH` envoient du JSON.

**[Modèle Angular](src/app/features/admin/groups/admin-groups.model.ts)** — `id` est l’identifiant en lecture seule de `dns_groups`, `name` une chaîne non vide unique après retrait des espaces externes, `mode` un mode de filtrage et `is_default` un booléen. Ces quatre champs sont obligatoires en réponse.

L’index partiel `idx_dns_groups_single_default` autorise **au plus un** groupe par défaut. Le [démarrage du DNS Proxy](../../dns-proxy/db.py) exige aussi sa présence. Maintenir **exactement un** groupe par défaut après chaque transaction, y compris si deux administrateurs agissent en même temps. Le groupe par défaut s’applique aux IP sans client enregistré.

#### GET /api/admin/groups

Lister les groupes et repérer le groupe par défaut. Exemple sans corps, `GET /api/admin/groups`. Réponse `200` avec les groupes. Prévoir les erreurs communes. Angular charge aussi `GET /api/admin/lists`, puis les associations de chaque groupe, avec au plus quatre lectures d’associations simultanées. Recherche et filtre de mode sont locaux. Les identifiants et noms doivent être uniques. Un tableau vide ou un nombre de groupes par défaut différent de un bloque les écritures et signale une configuration à corriger.

```json
[
  { "id": 1, "name": "Default", "mode": "blacklist", "is_default": true },
  { "id": 2, "name": "Mineurs", "mode": "whitelist", "is_default": false }
]
```

#### POST /api/admin/groups

Créer un groupe sans client ni association initiale. Exiger `name` et `mode`. Angular retire les espaces externes et vérifie l’unicité du nom en respectant la casse. Ne pas accepter de champ `lists` ou `is_default` à la création. Si des listes sont cochées, Angular les associe ensuite par `PUT` avec l’identifiant retourné. Réserver la promotion au rang de groupe par défaut à la modification. Exemple pour `POST /api/admin/groups`.

```json
{ "name": "Ateliers", "mode": "blacklist" }
```

**Réponse · 201** — Groupe créé.

```json
{ "id": 3, "name": "Ateliers", "mode": "blacklist", "is_default": false }
```

**Erreurs** — `409` pour un nom déjà pris, `422` si le nom ou le mode est invalide.

#### PATCH /api/admin/groups/{id}

Accepter `name`, `mode` et `is_default`. Angular envoie uniquement les champs modifiés. Exiger au moins un champ et conserver toute valeur omise. Pour `is_default: true`, sérialiser le changement, retirer le statut de l’ancien groupe et promouvoir le nouveau dans la même transaction. Refuser la désactivation isolée du seul groupe par défaut. Exemple de renommage avec `PATCH /api/admin/groups/3`.

```json
{ "name": "Ateliers réseau" }
```

**Réponse · 200** — Groupe modifié. Après une promotion, relire la collection pour obtenir les deux statuts.

```json
{ "id": 3, "name": "Ateliers réseau", "mode": "blacklist", "is_default": false }
```

**Erreurs** — `404` pour un groupe absent, `409` pour un nom déjà utilisé, la perte du groupe par défaut ou des associations incompatibles avec le nouveau mode, `422` pour un corps invalide. Angular demande de retirer les associations et d’enregistrer le groupe avant de changer son mode. Pour le groupe par défaut, désigner au préalable un autre groupe par défaut.

**Promotion** — Après confirmation, un seul `PATCH /api/admin/groups/3` porte le changement. Aucune requête de désactivation ne vise le groupe précédent.

```json
{ "is_default": true }
```

Réponse `200` après validation de la transaction.

```json
{ "id": 3, "name": "Ateliers réseau", "mode": "blacklist", "is_default": true }
```

#### DELETE /api/admin/groups/{id}

Supprimer un groupe non utilisé après contrôle. Exemple sans corps, `DELETE /api/admin/groups/3`. Réponse `204` sans JSON. Prévoir `404` si absent, `409` pour le groupe par défaut ou un groupe référencé par des clients et `422` pour un identifiant invalide.

`clients.group_id` impose `ON DELETE RESTRICT`. Les associations dans `group_lists` disparaissent en cascade sans supprimer de listes. Les journaux conservent le nom et mettent `group_id` à `NULL`.

### Associations entre groupes et listes

La clé primaire de `group_lists` est le couple `(group_id, list_id)`. Les deux identifiants sont obligatoires pour ajouter ou retirer un lien. La table SQL ne vérifie pas l’égalité entre mode et type. Exiger cette vérification dans FastAPI, comme dans [l’importeur](../../dns-proxy/import_lists.py).

Le proxy applique uniquement les listes **associées, actives et du type correspondant**. En mode whitelist, sans correspondance autorisée, la requête est bloquée. Angular avertit lorsqu’aucune whitelist associée ne cumule `enabled: true` et `domain_count > 0`. Cette configuration est possible pour un groupe en préparation. Le portail interdit sa promotion et empêche le retrait de la dernière whitelist utilisable du groupe par défaut.

**Groupe en service** — Selon la proposition de `webapp/backend/docs/DECISIONS.md`, refuser avec `409` toute perte de la dernière whitelist utilisable d’un groupe en service, y compris via modification de liste ou retrait de domaine. La page Groupes ne charge pas les fiches clients. FastAPI doit contrôler la règle dans la transaction. Confirmer que « en service » signifie groupe par défaut ou référencé par un client. En démonstration, les fiches clients déterminent quels groupes sont référencés. Un groupe redevient supprimable après réaffectation ou suppression de son dernier client, sauf s’il est le groupe par défaut.

**Enregistrement multiple** — Après le `POST` ou le `PATCH` éventuel, Angular compare les sélections et envoie uniquement les changements, un appel par lien, ajouts avant retraits. Chaque appel est indépendant. Au premier échec, arrêter la séquence, signaler un éventuel résultat partiel et relire le serveur sans rejouer les écritures. Relire aussi les groupes, le catalogue et les associations après succès. La promotion du groupe par défaut reste une transaction unique.

#### GET /api/admin/groups/{group_id}/lists

Lister les associations existantes, y compris celles des listes désactivées. Exemple sans corps, `GET /api/admin/groups/3/lists`. Réponse `200` avec un tableau d’objets **Liste** de la section 4. Utiliser `GET /api/admin/lists` pour les listes candidates. Prévoir `404` si le groupe est absent, `422` si son identifiant est invalide et `[]` si le groupe existe sans lien.

```json
[
  {
    "id": 22,
    "name": "Annonces",
    "list_type": "blacklist",
    "source_type": "local",
    "source_url": null,
    "enabled": true,
    "domain_count": 2
  }
]
```

#### PUT /api/admin/groups/{group_id}/lists/{list_id}

Associer une liste compatible sans modifier son état ni ses autres associations. Exemple sans corps, `PUT /api/admin/groups/3/lists/22`. Réponse proposée `204` sans JSON, y compris si le lien existe déjà. Prévoir `404` si une ressource manque, `409` si `dns_groups.mode` diffère de `lists.list_type` et `422` pour un identifiant invalide.

#### DELETE /api/admin/groups/{group_id}/lists/{list_id}

Retirer ce seul lien. Exemple sans corps, `DELETE /api/admin/groups/3/lists/22`. Réponse proposée `204` sans JSON, y compris si les deux ressources existent déjà sans association. Prévoir `404` si le groupe ou la liste manque, `409` si le retrait priverait un groupe en service de sa dernière whitelist utilisable et `422` pour un identifiant invalide. Conserver les deux ressources et tous leurs domaines.

### Clients IP

**Statut** — Les quatre opérations du [service Angular](src/app/features/admin/clients/admin-clients.service.ts) figurent en phase 9 dans `webapp/backend/docs/API_COMPATIBILITY.md` sur `origin/feature/backend` (`4497c65`). Les routes y sont proposées et restent à implémenter dans FastAPI. Les formats du contrat référencé par la matrice constituent la cible des tests HTTP du frontend.

**Accès** — Chaque appel exige le rôle `ADMIN` et un jeton Bearer valide. Appliquer les erreurs communes de la section 5, dont `401`, `403` et `5xx`. Aucun paramètre de requête. Le paramètre de chemin `id` est obligatoire pour modifier ou supprimer une fiche. Les `GET` et `DELETE` sont sans corps. Les `POST` et `PATCH` envoient un objet JSON. Refuser les champs inconnus ou en lecture seule avec `422`.

**[Modèle Angular](src/app/features/admin/clients/admin-clients.model.ts)** — Les quatre champs de réponse sont `id` (identifiant en lecture seule), `ip_address` (IP hôte unique), `name` (chaîne, éventuellement vide) et `group_id` (identifiant obligatoire d’un groupe existant). La comparaison du proxy est une égalité avec une adresse `INET`. Fournir une seule IPv4 ou IPv6 par fiche, sans préfixe de réseau. Le champ `ip_address` de configuration est distinct du filtre administrateur `ip` et de la valeur observée `query_logs.client_ip`.

**Adresses et doublons** — Angular retire les espaces externes et vérifie les quatre octets décimaux IPv4, sans zéros initiaux. Pour IPv6, il valide la syntaxe et compare les formes canoniques en minuscules, avec compression des zéros. Les variantes d’une même adresse, par exemple `2001:0DB8:0:0:0:0:0:17` et `2001:db8::17`, sont des doublons. Les masques, zones et notations avec port sont interdits. Une IPv4 et une IPv6 mappée IPv4 restent distinctes. FastAPI doit refaire les contrôles et traduire les conflits d’unicité sur `clients.ip_address` en `409`, y compris lors de deux écritures concurrentes.

**Affectation** — Le [DNS Proxy](../../dns-proxy/db.py) recherche une correspondance exacte de l’IP source avec `clients.ip_address`. Seule une adresse sans fiche utilise le groupe dont `is_default` vaut `true`. Le formulaire de création présélectionne ce groupe et enregistre son identifiant explicite. Modifier le groupe par défaut ne réaffecte donc aucune fiche. La [clé étrangère PostgreSQL](../../database/migrations/001_initial_schema.sql) interdit de supprimer un groupe référencé (`ON DELETE RESTRICT`). Une IP modifiée libère l’ancienne adresse, qui relève alors du défaut tant qu’elle reste sans fiche.

#### GET /api/admin/clients

Lister les fiches enregistrées avec leur groupe. Exemple sans corps, `GET /api/admin/clients`. Réponse `200` avec un tableau de clients. Renvoyer le tableau complet par identifiant croissant ou `[]`. Angular charge en parallèle `GET /api/admin/groups` et associe chaque fiche à son groupe par `group_id`. La recherche par nom, adresse ou groupe et le filtre par groupe sont locaux. Si un groupe est introuvable, si le groupe par défaut manque ou si des doublons sont détectés, la page signale une erreur et propose une relecture. Seules les erreurs HTTP communes sont prévues.

```json
[{ "id": 41, "ip_address": "192.0.2.17", "name": "Salle 12", "group_id": 1 }]
```

#### POST /api/admin/clients

Associer une IP à un seul groupe. Exiger `ip_address` et `group_id`. Le champ `name` est facultatif pour le serveur et vaut `""` par défaut. Angular envoie toujours les trois champs, y compris le nom vide. Le serveur génère `id` et gère les horodatages. Exemple pour `POST /api/admin/clients`.

```json
{ "ip_address": "2001:db8::17", "name": "Laboratoire", "group_id": 1 }
```

**Réponse · 201** — Client enregistré.

```json
{ "id": 42, "ip_address": "2001:db8::17", "name": "Laboratoire", "group_id": 1 }
```

**Erreurs** — `404` si le groupe est absent, `409` si l’IP est déjà enregistrée, y compris sous une représentation IPv6 équivalente, `422` pour une adresse, un nom ou un groupe invalide.

#### PATCH /api/admin/clients/{id}

Modifier `ip_address`, `name` ou `group_id`. Angular envoie uniquement les champs modifiés. Exiger au moins un champ et conserver toute valeur omise. Envoyer `name` égal à `""` pour effacer le nom. Exemple de réaffectation avec `PATCH /api/admin/clients/42`. Un `group_id` à `null` est interdit.

```json
{ "group_id": 2 }
```

**Réponse · 200** — Client réaffecté. Les anciens journaux gardent leur IP et leur groupe historiques.

```json
{ "id": 42, "ip_address": "2001:db8::17", "name": "Laboratoire", "group_id": 2 }
```

**Erreurs** — `404` pour un client ou groupe absent, `409` pour une IP déjà utilisée et `422` pour un corps invalide.

#### DELETE /api/admin/clients/{id}

Retirer la fiche. Exemple sans corps, `DELETE /api/admin/clients/42`. Réponse `204` sans JSON. Prévoir `404` si le client est absent et `422` pour un identifiant invalide. Le proxy utilisera le groupe par défaut pour les requêtes suivantes de cette IP tant qu’elle reste sans affectation. Les journaux antérieurs ne sont pas supprimés.

## 5. Erreurs et comportement attendu

L’interface exploite le statut HTTP. Elle n’affiche pas le détail brut du serveur. Pour les erreurs métier, proposer un objet JSON avec un champ `detail` de type chaîne. À la connexion, FastAPI renvoie un message générique pour `422`. Pour `429`, Angular lit aussi `Retry-After`. Ne pas renvoyer en clair les saisies sensibles, le fichier, les données SQL ou une trace interne. Exemple pour `401` sur la connexion.

```json
{
  "detail": "Identifiants invalides."
}
```

| Situation                                                                   | Comportement côté Angular                                                                                                            |
| --------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------ |
| `401` ou `403` à la connexion                                               | Même message de refus. Aucune session ouverte.                                                                                       |
| `429` à la connexion                                                        | Invitation à patienter. Décompte et envoi désactivé si `Retry-After` fournit un délai exploitable.                                   |
| `422` à la connexion                                                        | Message dédié au format de l’identifiant et du mot de passe. Aucun détail brut du serveur.                                           |
| `5xx`, délai dépassé ou erreur réseau à la connexion                        | Service de connexion indisponible.                                                                                                   |
| Échec de lecture ou données invalides sur `/stats`                          | Message et nouvelle tentative possible. Les derniers agrégats valides restent visibles en cas d’échec de l’actualisation.            |
| Échec de lecture ou données invalides sur `/me`                             | Message et nouvelle tentative possible. L’activité précédente est retirée de l’écran.                                                |
| `401` sur une route `/api/admin/`                                           | Effacement de la session et retour à la connexion, sans appel de déconnexion.                                                        |
| `403` sur une route `/api/admin/`                                           | Retrait des données et message de droits insuffisants.                                                                               |
| Autre échec ou réponse invalide sur `/api/admin/stats` ou `/api/admin/logs` | Retrait des données et possibilité de réessayer.                                                                                     |
| Lecture des listes impossible ou réponse invalide                           | Retrait des données et possibilité de réessayer.                                                                                     |
| `404` sur une écriture de métadonnées de liste                              | Fermeture du dialogue et invitation à relire les listes.                                                                             |
| `409` ou `422` sur une écriture de métadonnées de liste                     | Message de conflit ou de validation. Les données saisies sont conservées pour correction.                                            |
| Autre échec d’une écriture de métadonnées de liste                          | Aucun succès présumé. Actualiser les listes avant toute nouvelle tentative.                                                          |
| Lecture des domaines impossible ou incohérente                              | Afficher une erreur et permettre une nouvelle lecture.                                                                               |
| `409` ou `422` sur un ajout de domaine                                      | Signaler le doublon ou le nom refusé et conserver la saisie.                                                                         |
| `404` sur un ajout ou un retrait                                            | Signaler la disparition de la liste ou du domaine.                                                                                   |
| `404`, `409`, `413`, `422` à l’analyse ou à l’import                        | Invalider l’aperçu et signaler, selon le statut, une liste absente, un conflit, une taille excessive ou un fichier ou groupe refusé. |
| Échec réseau ou réponse invalide lors du remplacement                       | Ne pas rejouer le remplacement. Inviter à actualiser les listes avant toute nouvelle tentative.                                      |
| `404` sur une écriture d’exception                                          | Fermer la fenêtre et inviter à actualiser les listes et exceptions.                                                                  |
| `409` ou `422` sur une écriture d’exception                                 | Signaler un doublon de même portée ou des données invalides. Garder la saisie pour correction.                                       |
| Autre échec d’une écriture d’exception                                      | Aucun succès présumé. Actualiser avant une nouvelle tentative.                                                                       |
| Échec de lecture des groupes ou des associations                            | Bloquer les écritures et proposer une actualisation.                                                                                 |
| `404`, `409`, `422` ou autre échec sur un groupe ou une association         | Signaler la disparition, le conflit ou le refus de validation. Relire les données après un échec potentiellement partiel.            |
| Lecture des clients ou des groupes impossible                               | Ne pas afficher d’affectation supposée. Bloquer les écritures jusqu’à une nouvelle lecture valide.                                   |
| `404` pendant une écriture client                                           | Fermer la fenêtre et inviter à actualiser les clients et les groupes.                                                                |
| `409` ou `422` sur une création ou modification client                      | Signaler une adresse déjà attribuée ou un champ refusé. Conserver la saisie pour correction.                                         |
| Autre échec d’une écriture client                                           | Aucun succès présumé. Inviter à actualiser les données avant toute nouvelle tentative.                                               |
| Échec de déconnexion                                                        | Session locale effacée. Le client ne confirme pas la révocation distante.                                                            |

## 6. Opérations futures à valider

### POST /api/auth/refresh

**Option distincte, hors premier raccordement.** Le renouvellement évoqué dans le contrat précédent reste à arbitrer. Angular ne possède ni appel de renouvellement, ni restauration de session, ni gestion de cookie de renouvellement. Ne pas imposer cette dépendance aux 30 opérations actuelles.

La proposition initiale prévoit un cookie de renouvellement valide et obligatoire, sans paramètre d’URL ni jeton Bearer requis. Le nom du cookie, sa durée, sa rotation, sa révocation et la protection contre les requêtes intersites restent à définir. Exemple de corps JSON vide pour `POST /api/auth/refresh`.

```json
{}
```

**Réponse envisagée · 200** — Deux chaînes obligatoires dans la proposition initiale.

```json
{ "access_token": "<nouveau-jeton-fictif>", "token_type": "Bearer" }
```

Ce format ne suffit pas pour initialiser la session Angular actuelle. Si l’option est retenue, privilégier les cinq champs de la connexion ou prévoir un traitement spécifique. Prévoir `401` pour un cookie absent, révoqué ou expiré, `403` pour un refus, `422` pour un corps invalide et `5xx` si le service est indisponible.

## 7. Intégration et sécurité

### Chemin d’une requête

L’architecture cible suit [le guide d’intégration](../../docs/dns-proxy-guide.md) et [le contrat PostgreSQL](../../database/README.md). Les services FastAPI et Nginx restent à raccorder au [fichier Compose](../../docker-compose.yml).

```text
Navigateur ── HTTPS ──► Nginx ── /api/… ──► FastAPI ──► PostgreSQL
                          │                              ▲
                          └── fichiers Angular           │
Appareil ───── DNS ───► DNS Proxy ── règles et journaux ──┘
```

| Composant  | Responsabilité et accès                                                                                                                                                                                                                                                                                     |
| ---------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Angular    | Servir les fichiers de `dist/frontend/browser` produits en mode `production`. Le navigateur dialogue avec la même origine et ne reçoit aucune configuration PostgreSQL.                                                                                                                                     |
| Nginx      | Rejoindre `web_internal` uniquement. Servir les fichiers Angular et réserver `/api/` à FastAPI. Préserver la méthode, les paramètres, le corps et l’en-tête `Authorization`. Transmettre `Retry-After` au navigateur sur `429`.                                                                             |
| FastAPI    | Rejoindre `web_internal` et `db_internal`. Utiliser le rôle `dns_backend` vers `database:5432`, avec configuration injectée côté serveur. Valider les entrées, utiliser des requêtes paramétrées et des transactions pour les écritures liées.                                                              |
| PostgreSQL | Conserver les règles et l’historique. `dns_backend` dispose des opérations de gestion sur les six tables de configuration (`dns_groups`, `clients`, `lists`, `domains`, `group_lists` et `exceptions`), de la lecture seule sur `query_logs` et des droits `SELECT`, `INSERT`, `UPDATE` sur `list_imports`. |
| DNS Proxy  | Lire la configuration en base à chaque requête DNS et écrire les journaux avec le rôle `dns_proxy`. Aucune API HTTP du proxy ni synchronisation directe depuis le navigateur.                                                                                                                               |

### Transport, routage et délais

- Le délai Angular est de **10 secondes** par appel et de **60 secondes** pour chacune des deux requêtes multipart. Laisser le navigateur fixer le `Content-Type` et le séparateur multipart. Accorder les limites de poids et les délais de traitement de Nginx et de FastAPI.
- En production, servir le portail en HTTPS et acheminer `/api/` vers FastAPI via Nginx. Conserver le préfixe `/api` une seule fois comme dans `app/main.py` et restituer `Retry-After` sur `429`. Les erreurs de l’API doivent conserver leur statut HTTP, sans renvoyer le fichier `index.html` du portail. Voir [l’architecture du dépôt](../../docs/dns-proxy-guide.md).
- Aucun proxy local n’est déclaré dans [angular.json](angular.json). Sur la branche backend, `webapp/backend/compose.dev.yml` publie FastAPI sur `127.0.0.1:8000`. Les appels relatifs d’Angular n’atteignent pas automatiquement ce port. Pour l’essai complet, servir la compilation de production derrière le même point d’entrée que FastAPI, ou prévoir un proxy local équivalent.
- Les dix `GET` utilisent `cache: 'no-store'` dans le client. Prévoir aussi `Cache-Control: no-store` côté serveur pour la session, l’activité personnelle, le tableau de bord, les journaux DNS, les listes, leurs domaines, les exceptions, les groupes, leurs associations et les fiches clients. Exclure les mots de passe et les jetons des journaux.
- Vérifier le routage avec un accès direct à `/admin/lists` et une requête vers `/api/admin/lists`. Le premier doit charger l’application, qui applique ses guards. Le second doit renvoyer une réponse HTTP de l’API, y compris si la session est absente.
- La compilation de production ne comporte aucun remplacement de fournisseur par une simulation. Ne pas déployer les sorties `development` ou `demo`. L’absence d’API doit produire une erreur visible. Aucun compte de simulation à créer côté FastAPI.

### Session administrateur

1. Le [formulaire de connexion](src/app/features/public/login/login.ts) envoie le JSON de la section 3 puis [AuthService](src/app/core/auth/auth.service.ts) vérifie la réponse. En cas de succès, la destination est `/admin/dashboard`. Le frontend n’interprète pas le contenu du jeton.
2. La session reste en mémoire dans l’onglet. Ni mot de passe ni jeton ne sont écrits dans `localStorage` ou `sessionStorage`. Les [guards](src/app/core/auth/auth.guards.ts) orientent la navigation vers `/login` si nécessaire et laissent l’accueil public accessible.
3. Chaque service administrateur ajoute le jeton à ses appels. FastAPI doit vérifier le jeton, l’expiration, la révocation et le rôle à chaque opération. Éviter les secrets dans les URL, messages, traces et exemples. Limiter les tentatives de connexion. Voir les [recommandations OWASP sur le contrôle des accès REST](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).
4. L’expiration locale ferme la session. Si l’utilisateur est dans l’administration, Angular le renvoie à la connexion. Une déconnexion explicite envoie l’appel de révocation. Il n’existe aucun renouvellement automatique.

**Prérequis de la branche backend** — La migration `database/migrations/002_admin_auth.sql`, présente sur `origin/feature/backend`, crée `auth.admin_users` et `auth.admin_sessions`. Les comptes sont créés par la CLI avec le rôle `dns_admin_cli`. Le backend vérifie l’empreinte Argon2id du mot de passe et stocke uniquement l’empreinte du jeton opaque en base. Les fonctions de vérification et de révocation existent. Leur raccordement aux routes protégées et à la déconnexion reste à effectuer. L’importeur utilise le rôle distinct `dns_importer`. L’identité à inscrire dans `list_imports.performed_by` reste à valider.

### Détermination de l’IP pour Mon activité

L’IP identifie la source réseau observée. Elle ne suffit pas à reconnaître une personne ou à distinguer plusieurs postes derrière un NAT. Le [proxy DNS](../../dns-proxy/proxy.py) lit l’adresse de son correspondant réseau. `query_logs.client_ip` conserve cette valeur et ne référence pas `clients.id`.

1. Si Nginx est le seul point d’entrée, fixer les informations de transfert à partir de la source réellement observée et écarter celles que le navigateur aurait fournies. Si un autre mandataire précède Nginx, définir explicitement la chaîne de confiance. Voir [la gestion des en-têtes par Nginx](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_set_header).
2. Côté serveur ASGI, accepter ces informations uniquement depuis les mandataires autorisés. Définir les adresses de confiance conformément au [guide FastAPI sur les mandataires](https://fastapi.tiangolo.com/advanced/behind-a-proxy/). Ne jamais prendre directement la première valeur fournie dans `X-Forwarded-For` comme identité.
3. Utiliser une même adresse canonique pour rechercher le profil, compter les décisions et lire les dernières lignes personnelles. Ignorer ou rejeter toute tentative de sélection d’une autre IP sur `/api/me/activity`. Un filtre `ip` n’est prévu que sur les journaux administrateur.
4. Comparer les sources HTTP et DNS pour deux postes, en IPv4 et en IPv6. Vérifier les passerelles, le NAT, les éventuels résolveurs intermédiaires et la réattribution d’adresses. Si l’activité d’un poste ne peut pas être isolée, proposer `403` sans historique. Fixer la politique de conservation et la fenêtre d’accès avant ouverture de `/me`.

## 8. Décisions et recette commune

### Points à valider avec le responsable FastAPI

- [ ] **Routage** — tester la conservation de `/api`, des méthodes, des statuts et de `Retry-After` à travers Nginx en commençant par les deux routes disponibles.
- [ ] **Authentification** — vérifier avec la migration 002 le parcours réel de connexion, la limite de cinq tentatives et la révocation une fois la déconnexion raccordée. Distinguer les compteurs par processus d’une éventuelle limite complémentaire par source.
- [ ] **Statistiques** — comparer le nombre de domaines distincts et les décisions sur 24 h avec PostgreSQL, notamment pour des listes communes, inactives, vides ou sans groupe.
- [ ] **Activité** — vérifier la correspondance HTTP/DNS pour IPv4 et IPv6, les mandataires de confiance, les IP partagées, le groupe par défaut, le volume d’historique et la distinction entre absence de données et accès refusé.
- [ ] **Tableau de bord** — exposer la lecture interne après contrôle de session et vérifier les refus `401` et `403`, les 24 tranches et les classements.
- [ ] **Journaux** — exposer la lecture interne et vérifier la validation HTTP des paramètres, notamment `limit=10`, les filtres, les bornes UTC et les dates identiques départagées par identifiant.
- [ ] **Listes** — valider `domain_count`, les règles de provenance et d’unicité, le traitement des changements de type pour les groupes et exceptions associés, les conflits `409` et la suppression en cascade. Tester les quatre opérations sur une liste de test vide.
- [ ] **Domaines** — vérifier la normalisation IDNA avec le code Python, le tri, la portée des doublons et les réponses aux ajouts et retraits, notamment sur une liste distante.
- [ ] **Imports** — valider les deux envois multipart, le choix du groupe, les limites de poids et de durée dans Nginx et FastAPI, les plafonds de l’aperçu et la gestion d’une modification concurrente entre aperçu et confirmation. Vérifier la transaction et l’historique sur une base de test.
- [ ] **Exceptions** — vérifier la normalisation, l’unicité par portée, le changement de cible, les conflits `409` et la suppression en cascade. Tester un domaine bloqué dans deux blacklists avec une exception sur une seule.
- [ ] **Groupes** — vérifier la promotion atomique sous concurrence, le refus des suppressions protégées, la définition d’un groupe en service, le retrait de la dernière whitelist utilisable et la reprise après une association refusée.
- [ ] **Clients** — vérifier la normalisation IPv4 et IPv6, le refus des doublons concurrents, le nom vide, l’affectation à un groupe existant et le retour au groupe par défaut après suppression. Évaluer le volume de fiches avant de prévoir une pagination.
- [ ] **Session** — arbitrer séparément le renouvellement facultatif de la section 6.
- [ ] **Recette commune** — comparer ces exemples au schéma OpenAPI du backend. Tester une connexion suivie de la lecture du tableau de bord puis d’une déconnexion, les lectures vides et la détection d’un groupe par défaut manquant, une panne, puis deux clients distincts dont les journaux ne doivent jamais être mélangés.

### Scénarios de compatibilité prioritaires

| Essai sur un environnement de test                                                                         | Résultat attendu                                                                                                                                                                                                    |
| ---------------------------------------------------------------------------------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Après raccordement, se connecter, lire le tableau de bord, se déconnecter puis réutiliser le jeton révoqué | Navigation correcte puis `401` sur une lecture protégée. Vérifier aussi un rôle insuffisant (`403`).                                                                                                                |
| Consulter les données publiques et comparer deux sources sur `/me`                                         | Agrégats publics sans historique. Une requête personnelle ne renvoie que les données de sa source, même avec un sélecteur d’IP ajouté à la requête.                                                                 |
| Comparer les tranches horaires et les compteurs, puis tester une heure sans trafic                         | Totaux cohérents, tranches espacées d’une heure et zéros pour le créneau vide.                                                                                                                                      |
| Filtrer 11 journaux ou domaines puis passer à la seconde page                                              | `total: 11` sur les deux réponses, dix éléments puis un. Les bornes des journaux restent inclusives au début et exclusives à la fin.                                                                                |
| Ajouter deux formes du même domaine à une liste puis tenter de retirer une ligne d’une autre liste         | Ajout initial accepté, doublon refusé avec `409`, retrait hors liste refusé avec `404`.                                                                                                                             |
| Analyser un fichier erroné, annuler un aperçu valide puis confirmer un remplacement sur une liste de test  | Aucun changement avant confirmation. Après succès, contrôler les domaines, la provenance, l’état, le groupe, l’historique d’import et le compteur. Une erreur pendant la transaction doit préserver l’état initial. |
| Affecter une IP au groupe A, promouvoir B comme défaut, puis supprimer la fiche client                     | L’IP reste dans A avant suppression. Elle relève ensuite de B. Les journaux conservent leurs données historiques.                                                                                                   |

### Vérifications côté frontend

Dans `webapp/frontend`, lancer les tests puis construire la version destinée à l’intégration.

```powershell
npm.cmd test -- --watch=false
npm.cmd run build -- --configuration production
```

Les tests avec `HttpTestingController` examinent les méthodes, les URL et le traitement des réponses dans [le service d’authentification](src/app/core/auth/auth.service.spec.ts), [la connexion](src/app/features/public/login/login.spec.ts), [les statistiques](src/app/features/public/stats/stats.spec.ts), [le tableau de bord](src/app/features/admin/dashboard/dashboard.spec.ts), [les journaux](src/app/features/admin/logs/admin-logs.spec.ts), [les listes, leurs domaines et leurs imports](src/app/features/admin/lists/admin-lists.spec.ts), [les exceptions](src/app/features/admin/exceptions/admin-exceptions.spec.ts), [les groupes et leurs associations](src/app/features/admin/groups/admin-groups.spec.ts), [les clients](src/app/features/admin/clients/admin-clients.spec.ts) et [l’activité](src/app/features/public/my-activity/my-activity.spec.ts). Ils simulent les réponses HTTP. L’isolation des données par FastAPI, le routage via Nginx et la révocation effective des jetons restent à vérifier avec le backend.

Les [tests du format et de la simulation](src/app/features/admin/lists/domains/domains.spec.ts) couvrent les doublons, les fichiers invalides et le remplacement en mémoire. Pour essayer les deux types en démonstration, utiliser [local.txt](../../data/lists/blacklists/local.txt) et [minors.txt](../../data/lists/whitelists/minors.txt).
