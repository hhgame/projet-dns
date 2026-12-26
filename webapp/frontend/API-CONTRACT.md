# Vigie DNS — contrat provisoire entre Angular et FastAPI

**État du 26 décembre 2026 · À valider avec le responsable du backend.**

Les quinze opérations décrivent les échanges attendus par les services Angular. Le dépôt ne contient pas encore le serveur FastAPI ni son schéma OpenAPI. Les codes de succès indiqués sont proposés pour l’intégration. Les exemples sont fictifs.

## 1. Routes attendues par Angular

| Méthode et chemin                                  | Appelant                   | Entrée                                              | Succès proposé                                                |
| -------------------------------------------------- | -------------------------- | --------------------------------------------------- | ------------------------------------------------------------- |
| `POST /api/auth/login`                             | Connexion administrateur   | JSON `username`, `password`                         | `200` avec identité et jeton                                  |
| `POST /api/auth/logout`                            | Déconnexion administrateur | En-tête `Authorization: Bearer <jeton>`             | `204` sans corps                                              |
| `GET /api/public/stats`                            | Statistiques globales      | Aucune                                              | `200` avec agrégats ou `204`                                  |
| `GET /api/me/activity`                             | Mon activité               | Aucune, IP déterminée par le serveur                | `200` avec profil, compteurs et historique ou `204`           |
| `GET /api/admin/stats`                             | Tableau de bord            | En-tête `Authorization: Bearer <jeton>`             | `200` avec compteurs, série, classements et requêtes ou `204` |
| `GET /api/admin/logs`                              | Journaux DNS               | Jeton Bearer, pagination, ordre et filtres          | `200` avec `total` et `items` ou `204`                        |
| `GET /api/admin/lists`                             | Listes de filtrage         | Jeton Bearer                                        | `200` avec un tableau de listes                               |
| `POST /api/admin/lists`                            | Création d’une liste       | Jeton Bearer et JSON                                | `201` avec la liste créée                                     |
| `PATCH /api/admin/lists/{id}`                      | Modification ou activation | Jeton Bearer, identifiant et JSON                   | `200` avec la liste mise à jour                               |
| `DELETE /api/admin/lists/{id}`                     | Suppression d’une liste    | Jeton Bearer et identifiant                         | `204` sans corps                                              |
| `GET /api/admin/lists/{id}/domains`                | Domaines de la liste       | Jeton Bearer, `q`, `offset`, `limit`                | `200` avec `total` et `items`                                 |
| `POST /api/admin/lists/{id}/domains`               | Ajout d’un domaine         | Jeton Bearer et JSON `domain`                       | `201` avec la liste mise à jour                               |
| `DELETE /api/admin/lists/{id}/domains/{domain_id}` | Retrait d’un domaine       | Jeton Bearer et identifiants                        | `200` avec la liste mise à jour                               |
| `POST /api/admin/lists/{id}/import/preview`        | Aperçu d’import            | Jeton Bearer, fichier et type                       | `200` avec bilan, échantillon, erreurs et groupes             |
| `POST /api/admin/lists/{id}/import`                | Remplacement confirmé      | Jeton Bearer, fichier, type, groupe et confirmation | `200` avec la liste mise à jour                               |

Les journaux et la consultation des domaines utilisent des paramètres de requête. Les statistiques publiques et l’activité personnelle sont accessibles sans session administrateur. Angular transmet le jeton pour les routes `/api/admin/` et la déconnexion.

### Transport et déploiement

- Les chemins commençant par `/api/` utilisent l’origine du navigateur. Les corps sont en JSON UTF-8, sauf les deux envois de fichier en `multipart/form-data`. Angular laisse le navigateur définir le `Content-Type` et le séparateur multipart. Chaque appel expire côté Angular après 10 secondes, ou 60 secondes pour les fichiers.
- En production, servir le portail en HTTPS et acheminer `/api/` vers FastAPI via Nginx. Convenir de la conservation ou du retrait du préfixe pour éviter une duplication. Les erreurs de l’API doivent conserver leur statut HTTP, sans renvoyer le fichier `index.html` du portail. Voir [l’architecture du dépôt](../../docs/dns-proxy-guide.md).
- Aucun proxy local n’est déclaré dans [angular.json](angular.json). Un processus FastAPI sur un autre port ne recevra pas automatiquement les appels. Pour l’essai complet, servir la compilation de production derrière le même point d’entrée que FastAPI, ou prévoir un proxy local équivalent.
- Les six `GET` utilisent `cache: 'no-store'` dans le client. Prévoir aussi `Cache-Control: no-store` côté serveur pour la session, l’activité personnelle, le tableau de bord, les journaux DNS, les listes et leurs domaines. Exclure les mots de passe et les jetons des journaux.

### Choisir le mode de vérification

Commandes à exécuter dans `webapp/frontend`.

| Configuration | Commande                                | Connexion et déconnexion | `/stats` et `/me` | `/admin/dashboard` | `/admin/logs` et `/admin/lists`      |
| ------------- | --------------------------------------- | ------------------------ | ----------------- | ------------------ | ------------------------------------ |
| `development` | `npm.cmd start`                         | Simulées                 | HTTP              | Simulé             | Indisponible avec la session simulée |
| `demo`        | `npm.cmd start -- --configuration demo` | Simulées                 | Simulées          | Simulé             | Simulés                              |
| `production`  | `npm.cmd run build`                     | HTTP                     | HTTP              | HTTP               | HTTP                                 |

En développement, une connexion réussie ne valide donc pas FastAPI. Pour déployer, utiliser exclusivement la sortie `dist/frontend/browser` d’une compilation de production. Une erreur HTTP ne déclenche aucun repli sur des données de démonstration.

Les remplacements de fichiers isolent les données fictives dans [le fournisseur d’authentification](src/app/core/auth/auth.provider.development.ts), [le fournisseur du tableau de bord](src/app/features/admin/dashboard/admin-stats.provider.demo.ts), [le fournisseur des journaux](src/app/features/admin/logs/admin-logs.provider.demo.ts), [le fournisseur des listes](src/app/features/admin/lists/admin-lists.provider.demo.ts), [le service des statistiques publiques](src/app/features/public/stats/public-stats.service.demo.ts) et [le service d’activité](src/app/features/public/my-activity/my-activity.service.demo.ts). Les composants et leurs modèles HTML affichent les valeurs reçues et l’indication du mode actif.

## 2. Session administrateur

### POST /api/auth/login

[Service HTTP](src/app/core/auth/auth-api.ts) · [Validation de la session](src/app/core/auth/auth.service.ts) · [Formulaire](src/app/features/public/login/login.ts)

**Corps JSON obligatoire**, sans en-tête d’autorisation.

```json
{
  "username": "operateur",
  "password": "<mot-de-passe-de-test>"
}
```

Le formulaire retire les espaces aux extrémités de `username` et accepte de 3 à 64 caractères. Il envoie `password` tel quel, de 8 à 128 caractères. Ces limites sont à confirmer pour les comptes existants. Un modèle de requête JSON est attendu côté FastAPI. Une route utilisant uniquement [OAuth2PasswordRequestForm](https://fastapi.tiangolo.com/tutorial/security/simple-oauth2/) attendrait des données de formulaire et nécessiterait une adaptation.

**Réponse proposée · 200 OK**

```json
{
  "username": "operateur",
  "role": "ADMIN",
  "token_type": "Bearer",
  "access_token": "jeton-fictif-pour-exemple",
  "expires_in": 900
}
```

Les cinq champs sont obligatoires. L’identifiant est une chaîne non vide, le rôle vaut exactement `ADMIN`, le type vaut `Bearer` et le jeton est une chaîne non vide sans espaces. `expires_in` est une durée entière de 1 à 86 400 secondes à partir de la réception. Les 900 secondes de l’exemple correspondent à la simulation.

**Écart avec le PDF Personne 2.** Une réponse limitée à `access_token` et `token_type` est refusée par Angular. Le frontend ne décode pas les champs d’un JWT. Il conserve le jeton en mémoire dans l’onglet, sans stockage persistant ni renouvellement. Un rechargement exige une nouvelle connexion. L’expiration locale ferme la session, y compris si l’utilisateur est actif.

### POST /api/auth/logout

Le client envoie `Authorization: Bearer <access_token>` sans corps. Le serveur doit révoquer le jeton. **Réponse proposée · 204 No Content**, sans JSON. Confirmer le comportement si le jeton est déjà révoqué ou expiré.

Angular ferme la session locale immédiatement, même en cas d’erreur réseau. Dans ce cas, la révocation serveur reste à confirmer. Un rechargement ou une expiration locale ne déclenche pas cette requête. Les futurs contrôles d’administration devront vérifier l’autorisation côté serveur à chaque requête, indépendamment des guards Angular. Voir les [recommandations OWASP pour les API REST](https://cheatsheetseries.owasp.org/cheatsheets/REST_Security_Cheat_Sheet.html).

## 3. Statistiques, activité, journaux et listes

### Règles communes aux trois réponses statistiques

Les compteurs sont des entiers JSON de 0 à 9 007 199 254 740 991, sans guillemets. `total = allowed + blocked`. Les réponses incohérentes sont rejetées. Le champ `block_rate` est facultatif. S’il est fourni, on propose un pourcentage entre 0 et 100. Angular recalcule toujours le taux à partir des volumes. Si `total` vaut zéro, le taux est indéfini et le serveur peut omettre `block_rate`.

Une réponse `204` sans corps ou `200` avec `null` signifie qu’aucune donnée n’est disponible. Préférer `200` avec des compteurs nuls lorsque le profil ou la configuration restent connus. Le frontend affiche l’heure locale de réception des données. La période de calcul reste à convenir.

### GET /api/public/stats

[Service](src/app/features/public/stats/public-stats.service.ts) · [Modèle et contrôles](src/app/features/public/stats/public-stats.model.ts)

Aucun filtre, aucune IP, aucun en-tête d’autorisation. **Réponse proposée · 200 OK**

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

Les cinq compteurs sont requis. `active_lists` compte les listes actives et `total_domains` les domaines filtrés. Confirmer si le calcul porte sur les listes activées ou seulement celles appliquées à un groupe, comment dédupliquer les domaines et comment traiter listes blanches et exceptions.

**Confidentialité.** L’API publique doit retourner uniquement ces agrégats. Exclure les IP, journaux, noms de domaines et classements `top_allowed` ou `top_blocked` proposés dans le PDF. Angular ignore les champs supplémentaires, mais ils resteraient visibles dans la réponse réseau. Utiliser un [modèle de réponse FastAPI](https://fastapi.tiangolo.com/tutorial/response-model/) dédié.

### GET /api/me/activity

[Service](src/app/features/public/my-activity/my-activity.service.ts) · [Modèle et contrôles](src/app/features/public/my-activity/activity.model.ts) · [Recherche et pagination](src/app/features/public/my-activity/activity-history.ts)

Le navigateur ne fournit aucun sélecteur d’appareil. Les filtres de domaine et de décision et la pagination de 10 lignes sont locaux. Aucun `ip`, `client_ip`, `limit`, `offset` ou `page` n’est envoyé. **Réponse proposée · 200 OK**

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

Le PDF et la démonstration proposent les 100 dernières requêtes. Le service HTTP accepte la liste reçue sans imposer cette limite. La recherche porte donc uniquement sur les lignes renvoyées. Une pagination côté serveur ferait évoluer ce contrat.

**Isolation des appareils.** FastAPI doit déterminer la source, puis restreindre à cette source le profil, les compteurs et les journaux avant leur transmission. Ne jamais utiliser un paramètre fourni par le navigateur pour choisir l’IP. Derrière Nginx, n’accepter les informations de transfert que des [mandataires de confiance](https://fastapi.tiangolo.com/advanced/behind-a-proxy/). Vérifier que l’adresse observée par l’API correspond à celle des journaux DNS. Une IP partagée ou réattribuée ne garantit pas l’identité d’un appareil. Si la source ne peut pas être distinguée, convenir d’une réponse sans historique, par exemple `403`.

### GET /api/admin/stats

[Service HTTP](src/app/features/admin/dashboard/admin-stats.service.ts) · [Modèle et contrôles](src/app/features/admin/dashboard/admin-stats.model.ts) · [Tableau de bord](src/app/features/admin/dashboard/dashboard.ts)

Le tableau de bord demande un seul instantané à l’ouverture puis à chaque actualisation. L’en-tête `Authorization: Bearer <access_token>` est obligatoire. Aucun paramètre ni corps. FastAPI doit vérifier la session et le rôle `ADMIN` avant de renvoyer les adresses des clients, les domaines ou les requêtes. Le tableau de bord n’appelle pas `/api/admin/logs`.

**Réponse proposée · 200 OK** pour les 24 dernières heures. Cet exemple illustre un réseau démarré il y a deux heures, avec deux tranches disponibles.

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

Tous les champs sont requis sauf `block_rate`. Les horodatages suivent le format ISO 8601 en UTC avec suffixe `Z`. Le portail les affiche en heure locale.

| Champ                                           | Définition proposée                                                                                                                                                                                                                                                                 |
| ----------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `total`, `allowed`, `blocked`                   | Requêtes de tout le réseau sur la même période que le graphique et les classements.                                                                                                                                                                                                 |
| `total_clients`, `total_groups`, `active_lists` | Configuration au moment de la lecture. Compter les clients enregistrés, les groupes y compris le groupe par défaut et les listes activées.                                                                                                                                          |
| `timeline`                                      | Jusqu’à 24 tranches consécutives de 60 minutes. Chaque `timestamp` marque le début inclus de la tranche. Compter les requêtes autorisées et bloquées par tranche, avec des zéros pour les heures sans trafic. Les sommes doivent correspondre aux agrégats si la série est fournie. |
| `top_blocked`                                   | Les cinq domaines les plus bloqués, par nombre décroissant de blocages (`hits`).                                                                                                                                                                                                    |
| `top_clients`                                   | Les cinq IP les plus actives, par nombre décroissant de requêtes (`total`). `blocked` est le sous-ensemble bloqué pour cette IP.                                                                                                                                                    |
| `recent_queries`                                | Les cinq dernières requêtes, de la plus récente à la plus ancienne. Même format que `logs` de `/api/me/activity`, avec `client_ip` obligatoire sur chaque ligne.                                                                                                                    |

Les quatre tableaux peuvent être vides (`[]`). Angular trie la série par heure et limite chaque classement et l’historique à cinq lignes. Si le réseau est configuré sans trafic, conserver les compteurs de configuration et renvoyer des volumes nuls. Le taux s’affiche alors sous la forme « — ». Réserver `204` à l’absence d’instantané.

**À valider par rapport au PDF Personne 2.** Ajouter `total_clients`, `total_groups`, `timeline` et `recent_queries` à cette réponse. Le tableau de bord n’exploite pas `total_domains`, `top_allowed` ni `top_reasons`.

### GET /api/admin/logs

[Service HTTP](src/app/features/admin/logs/admin-logs.service.ts) · [Modèles et contrôles](src/app/features/admin/logs/admin-logs.model.ts) · [Page Angular](src/app/features/admin/logs/admin-logs.ts)

Lecture seule, sans corps, avec `Authorization: Bearer <access_token>`. FastAPI vérifie à chaque lecture la validité du jeton et le rôle `ADMIN` avant de calculer le total ou de retourner les entrées. Ne pas exposer les journaux aux routes publiques. Le [schéma PostgreSQL](../../database/migrations/001_initial_schema.sql) attribue au rôle `dns_backend` le droit de lecture sur `query_logs`.

**Paramètres de requête proposés**

| Paramètre    | Valeur transmise                                                                                                                                                                |
| ------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `limit`      | Taille de page, fixée à 10 dans Angular. Prévoir une limite maximale côté serveur.                                                                                              |
| `offset`     | Nombre de lignes à ignorer après filtrage, à partir de 0.                                                                                                                       |
| `order`      | `desc` par défaut, `asc` pour les plus anciennes en premier. Trier par `timestamp`, puis par `id` dans le même sens en cas d’égalité.                                           |
| `ip`         | Facultatif. Fragment littéral d’une adresse IPv4 ou IPv6 dans sa représentation textuelle sans masque.                                                                          |
| `domain`     | Facultatif. Fragment littéral du domaine.                                                                                                                                       |
| `group_name` | Facultatif. Fragment littéral du nom de groupe au moment de la requête.                                                                                                         |
| `action`     | Facultatif. Décision exacte `ALLOWED` ou `BLOCKED`.                                                                                                                             |
| `from`, `to` | Bornes facultatives ISO 8601 UTC. `from` inclus, `to` exclu. Le navigateur convertit le début du premier jour local et le début du lendemain du dernier jour local sélectionné. |

Angular omet les filtres vides. Les filtres se cumulent avec un ET logique. La recherche de texte ignore la casse. Les caractères `%` et `_` doivent rester littéraux. Le serveur applique les filtres, compte les lignes correspondantes, trie, puis extrait la page. Un changement de filtre ou de tri ramène à la première page. L’actualisation conserve la page et les critères. Éviter de consigner les paramètres contenant des IP ou des domaines dans les journaux HTTP.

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
- **Écart avec le PDF Personne 2.** Le tableau brut et la limite de 200 lignes sont remplacés par une réponse paginée. Le filtre `reason` envisagé dans le PDF n’est pas envoyé. Le nom de la liste est fourni séparément.

**Export CSV local.** Le [générateur CSV](src/app/features/admin/logs/logs-csv.ts) reprend les huit colonnes visibles, en séparant date et heure locales. Il exporte uniquement la page courante dans son ordre d’affichage, sans requête supplémentaire, identifiant interne, motif brut ou jeton. L’export utilise UTF-8 avec BOM, des points-virgules et des champs entre guillemets. Les guillemets internes sont doublés, les contrôles et sauts de ligne remplacés par des espaces et les débuts de formule neutralisés par une apostrophe. Tenir compte des [limites de ces protections dans les tableurs décrites par OWASP](https://owasp.org/www-community/attacks/CSV_Injection), en particulier après réenregistrement. Le fichier contient des IP et des domaines et doit rester réservé aux administrateurs.

### Listes de filtrage

[Service HTTP](src/app/features/admin/lists/admin-lists.service.ts) · [Modèles et contrôles](src/app/features/admin/lists/admin-lists.model.ts) · [Formulaire](src/app/features/admin/lists/list-dialog.ts) · [Schéma PostgreSQL](../../database/migrations/001_initial_schema.sql)

Les quatre opérations exigent `Authorization: Bearer <access_token>` et un contrôle du rôle `ADMIN` par FastAPI. Elles portent uniquement sur les métadonnées des listes. Aucun téléchargement, import de fichier, changement de groupe ni ajout de domaine n’est déclenché. Les exemples ci-dessous décrivent une proposition à valider avec le backend.

| Champ          | Règles proposées                                                                                                                                                                                                             |
| -------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `id`           | Identifiant généré par PostgreSQL, entier positif représentable exactement en JavaScript. Lecture seule.                                                                                                                     |
| `name`         | Nom obligatoire, après suppression des espaces aux extrémités. Unicité dans toute la table `lists`. La comparaison distingue les majuscules des minuscules, comme la contrainte `UNIQUE` actuelle.                           |
| `list_type`    | Valeur exacte `blacklist` ou `whitelist`.                                                                                                                                                                                    |
| `source_type`  | Valeur exacte `local` ou `remote`. Valeur initiale `local`.                                                                                                                                                                  |
| `source_url`   | Chaîne ou `null` en base. Pour les écritures du formulaire, envoyer `null` en mode local et exiger une URL HTTP ou HTTPS absolue sans identifiants en mode distant. Cette règle supplémentaire est à confirmer côté FastAPI. |
| `enabled`      | Booléen, initialement `true`. Une liste activée doit encore être associée à un groupe compatible pour être utilisée par le proxy.                                                                                            |
| `domain_count` | Entier positif ou nul, calculé côté backend en comptant les lignes de `domains` par `list_id`, y compris zéro pour les listes vides. Lecture seule.                                                                          |

La table `lists` contient aussi `created_at` et `updated_at`. Ces horodatages sont gérés par le serveur. Le frontend ne les envoie pas. Le serveur doit maintenir `updated_at` à chaque modification.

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

### POST /api/admin/lists

Les cinq champs modifiables sont envoyés en JSON. Le serveur génère l’identifiant et crée la liste vide sans l’associer automatiquement à un groupe.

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

### PATCH /api/admin/lists/{id}

L’identifiant de la liste figure dans le chemin. Appliquer uniquement les champs présents et distinguer un champ absent de `source_url: null`. Le formulaire envoie les cinq champs modifiables ensemble. Une modification de provenance conserve les domaines existants.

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

### DELETE /api/admin/lists/{id}

Après confirmation explicite, sans corps. **Réponse proposée · 204 No Content**. La suppression en cascade concerne les domaines, les exceptions liées à cette liste et les associations dans `group_lists`. Les groupes et exceptions globales sont conservés. PostgreSQL conserve également les journaux et l’historique des imports, avec mise à `NULL` des références à la liste supprimée.

La page attend la réussite de chaque écriture avant de modifier les lignes affichées. Les opérations échouées ne sont pas rejouées automatiquement. En mode `demo`, les modifications résident uniquement en mémoire et sont réinitialisées lors de la déconnexion ou du rechargement.

### Domaines et imports de listes existantes

Les cinq opérations suivantes exigent le rôle `ADMIN` et le jeton Bearer. Interpréter `{id}` comme l’identifiant positif de la liste existante. Vérifier les droits et l’existence de la liste à chaque appel. Les noms et les identifiants de domaine sont propres à cette liste. Seul FastAPI écrit dans PostgreSQL.

### GET /api/admin/lists/{id}/domains

Sans corps. La recherche et la pagination s’effectuent côté serveur.

| Paramètre | Valeur envoyée                                                                                                                                      |
| --------- | --------------------------------------------------------------------------------------------------------------------------------------------------- |
| `limit`   | `10` domaines par page.                                                                                                                             |
| `offset`  | Nombre de domaines à sauter, à partir de `0`.                                                                                                       |
| `q`       | Facultatif. Sous-chaîne littérale du domaine normalisé, sans distinction de casse. Les espaces de début et de fin sont retirés. Champ omis si vide. |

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

### POST /api/admin/lists/{id}/domains

Corps JSON pour ajouter un domaine. Angular effectue une prévalidation et transmet la saisie sans les espaces externes. Le serveur doit normaliser le nom comme le DNS Proxy et garantir l’unicité sur `(list_id, domain)`, y compris lors de deux ajouts simultanés.

```json
{ "domain": "Münich.Example." }
```

**Réponse proposée · 201 Created** avec l’objet liste complet, au même format que chaque élément de `GET /api/admin/lists`. Le nouveau domaine est stocké sous la forme `xn--mnich-kva.example`. Refuser les doublons dans la même liste avec `409` et les noms invalides avec `422`. Le même domaine peut exister dans une autre liste.

### DELETE /api/admin/lists/{id}/domains/{domain_id}

Sans corps. Après confirmation, supprimer uniquement la ligne de `domains` qui correspond aux deux identifiants. Renvoyer `404` si la ligne est absente ou appartient à une autre liste. Le retrait individuel du dernier domaine laisse la liste vide.

**Réponse proposée · 200 OK** avec l’objet liste complet. L’ajout et le retrait individuels conservent la provenance, l’état et les associations. Recalculer `domain_count` sur toute la liste. Angular actualise ensuite les domaines par `GET`.

### POST /api/admin/lists/{id}/import/preview

Dès la sélection du fichier, transmettre un corps `multipart/form-data` contenant `file` (fichier original) et `list_type` (`blacklist` ou `whitelist`). **L’aperçu ne modifie aucune donnée**, y compris l’historique des imports. Vérifier le type de la liste et fournir les groupes existants dont le mode correspond.

Règles issues de [l’importeur du DNS Proxy](../../dns-proxy/import_lists.py) et du [guide du dépôt](../../docs/dns-proxy-guide.md) à appliquer lors de l’analyse et du remplacement.

- Lire en UTF-8 strict, avec ou sans BOM. Retirer les commentaires à partir de `#`, ignorer les lignes vides, séparer les champs par espaces ou tabulations.
- Accepter les domaines simples et le format `hosts`. Si le premier champ est une IPv4 ou une IPv6, l’ignorer. Traiter tous les noms restants, y compris les alias. Une IP seule ne fournit aucun domaine.
- Pour chaque nom, supprimer les points finaux, encoder avec le codec IDNA du proxy, convertir en minuscules. Longueur maximale de 253 caractères ASCII et de 1 à 63 par label. Seuls les lettres ASCII, les chiffres et les tirets intérieurs sont permis. Un label unique est admis.
- Dédupliquer après normalisation et trier. Un fichier sans domaine ou contenant une erreur interdit tout remplacement. Les doublons sont comptés et ignorés. La simulation utilise le navigateur pour IDNA et peut différer du codec Python sur certains caractères.

**Réponse proposée · 200 OK**, y compris pour un fichier analysé avec des erreurs. Exemple pour une blacklist avec deux domaines valides et une erreur à la ligne 4.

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

### POST /api/admin/lists/{id}/import

Après le choix du groupe et la confirmation explicite, renvoyer le **même fichier original** en `multipart/form-data`. Les champs sont `file`, `list_type`, `group_id` (identifiant positif envoyé en texte) et `confirm_replace` (valeur `true` obligatoire). Le serveur doit refaire l’intégralité des contrôles sur le fichier et la base, indépendamment de l’aperçu. Refuser toute incohérence avant modification.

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

## 4. Erreurs et comportement attendu

L’interface exploite le statut HTTP. Elle n’affiche pas le détail brut du serveur. Pour les erreurs métier, on propose un objet JSON avec un message générique, par exemple pour `401`.

```json
{
  "detail": "Identifiants invalides."
}
```

| Situation                                                                   | Comportement côté Angular                                                                                                                                        |
| --------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `401` ou `403` à la connexion                                               | Même message de refus. Aucune session ouverte.                                                                                                                   |
| `429` à la connexion                                                        | Invitation à patienter. Le client ne lit pas encore `Retry-After`.                                                                                               |
| `422` de validation, `5xx`, délai dépassé ou erreur réseau à la connexion   | Service indisponible. Éviter de renvoyer les valeurs sensibles dans les [erreurs de validation FastAPI](https://fastapi.tiangolo.com/tutorial/handling-errors/). |
| Échec de lecture ou données invalides sur `/stats`                          | Message et nouvelle tentative possible. Les derniers agrégats valides restent visibles en cas d’échec de l’actualisation.                                        |
| Échec de lecture ou données invalides sur `/me`                             | Message et nouvelle tentative possible. L’activité précédente est retirée de l’écran.                                                                            |
| `401` sur une route `/api/admin/`                                           | Effacement de la session et retour à la connexion, sans appel de déconnexion.                                                                                    |
| `403` sur une route `/api/admin/`                                           | Retrait des données et message de droits insuffisants.                                                                                                           |
| Autre échec ou réponse invalide sur `/api/admin/stats` ou `/api/admin/logs` | Retrait des données et possibilité de réessayer.                                                                                                                 |
| Lecture des listes impossible ou réponse invalide                           | Retrait des données et possibilité de réessayer.                                                                                                                 |
| `404` sur une écriture de liste                                             | Fermeture du dialogue et invitation à relire les listes.                                                                                                         |
| `409` ou `422` sur une écriture de liste                                    | Message de conflit ou de validation. Les données saisies sont conservées pour correction.                                                                        |
| Autre échec d’une écriture de liste                                         | Aucun succès présumé. Actualiser les listes avant toute nouvelle tentative.                                                                                      |
| Lecture des domaines impossible ou incohérente                              | Afficher une erreur et permettre une nouvelle lecture.                                                                                                           |
| `409` ou `422` sur un ajout de domaine                                      | Signaler le doublon ou le nom refusé et conserver la saisie.                                                                                                     |
| `404` sur un ajout ou un retrait                                            | Signaler la disparition de la liste ou du domaine.                                                                                                               |
| `404`, `409`, `413`, `422` à l’analyse ou à l’import                        | Invalider l’aperçu et indiquer la cause probable entre liste absente, conflit, taille excessive et fichier ou groupe refusé.                                     |
| Échec réseau ou réponse invalide lors du remplacement                       | Ne pas rejouer le remplacement. Inviter à actualiser les listes avant toute nouvelle tentative.                                                                  |
| Échec de déconnexion                                                        | Session locale effacée. Le client ne confirme pas la révocation distante.                                                                                        |

## 5. Pistes du PDF Personne 2 à arbitrer séparément

**La route de renouvellement ci-dessous n’est appelée par aucun service Angular actuel.**

### POST /api/auth/refresh

Le PDF envisage un cookie de renouvellement, un corps JSON `{}` et une réponse `200` contenant `access_token` et `token_type`. Aucun paramètre d’URL.

```json
{
  "access_token": "nouveau-jeton-fictif",
  "token_type": "Bearer"
}
```

Cette piste nécessite une décision explicite sur le cookie, sa révocation, la protection des requêtes et la restauration de session. Pour réutiliser le service actuel, harmoniser la réponse avec les cinq champs de connexion. Aucune dépendance à cette route pour le premier raccordement.

Les [routes de navigation administrateur](src/app/features/admin/admin.routes.ts) ne définissent aucun contrat HTTP. Les chemins, méthodes et schémas de gestion des exceptions, groupes et clients restent à concevoir. Le [schéma PostgreSQL](../../database/migrations/001_initial_schema.sql) fournit des noms et des contraintes, sans fixer cette interface.

## 6. Décisions avant le premier essai FastAPI

- [ ] **Routage** — fixer le préfixe transmis à FastAPI, les chemins sans barre finale et le point d’entrée local pour tester les quinze opérations ensemble.
- [ ] **Authentification** — confirmer JSON, limites de saisie, rôle `ADMIN`, cinq champs de réponse, durée du jeton, révocation, limitation des tentatives et traitement des erreurs `401`, `403`, `422` et `429`.
- [ ] **Statistiques** — fixer la période, le fuseau, le sens des deux compteurs de filtrage et la convention de `block_rate`. Valider le schéma public sans donnée individuelle.
- [ ] **Activité** — vérifier la correspondance HTTP/DNS pour IPv4 et IPv6, les mandataires de confiance, les IP partagées, le groupe par défaut, le volume d’historique et la distinction entre absence de données et accès refusé.
- [ ] **Tableau de bord** — valider la fenêtre glissante de 24 heures, les tranches horaires, la définition des compteurs de configuration et la limite de cinq lignes par tableau. Vérifier les refus `401` et `403`.
- [ ] **Journaux** — confirmer le format paginé, les filtres partiels, les bornes UTC, le tri stable, le nom historique de la liste et les contrôles du rôle. Vérifier la pagination pendant les insertions et la purge des entrées.
- [ ] **Listes** — valider `domain_count`, les règles de provenance et d’unicité, le traitement des changements de type pour les groupes associés, les conflits `409` et la suppression en cascade. Tester les quatre opérations sur une liste de test vide.
- [ ] **Domaines** — vérifier la normalisation IDNA avec le code Python, le tri, la portée des doublons et les réponses aux ajouts et retraits, notamment sur une liste distante.
- [ ] **Imports** — valider les deux envois multipart, le choix du groupe, les limites de poids et de durée dans Nginx et FastAPI, les plafonds de l’aperçu et la gestion d’une modification concurrente entre aperçu et confirmation. Vérifier la transaction et l’historique sur une base de test.
- [ ] **Recette commune** — comparer ces exemples au schéma OpenAPI du backend. Tester une connexion suivie de la lecture du tableau de bord puis d’une déconnexion, les six lectures vides, une panne, puis deux clients distincts dont les journaux ne doivent jamais être mélangés.

## 7. Vérifications reproductibles

Dans `webapp/frontend`, lancer les tests puis construire la version destinée à l’intégration.

```powershell
npm.cmd test -- --watch=false
npm.cmd run build -- --configuration production
```

Les tests avec `HttpTestingController` examinent les méthodes, les URL et le traitement des réponses dans [le service d’authentification](src/app/core/auth/auth.service.spec.ts), [la connexion](src/app/features/public/login/login.spec.ts), [les statistiques](src/app/features/public/stats/stats.spec.ts), [le tableau de bord](src/app/features/admin/dashboard/dashboard.spec.ts), [les journaux](src/app/features/admin/logs/admin-logs.spec.ts), [les listes, leurs domaines et leurs imports](src/app/features/admin/lists/admin-lists.spec.ts) et [l’activité](src/app/features/public/my-activity/my-activity.spec.ts). Ils simulent les réponses HTTP. L’isolation des données par FastAPI, le routage via Nginx et la révocation effective des jetons restent à vérifier avec le backend.

Les [tests du format et de la simulation](src/app/features/admin/lists/domains/domains.spec.ts) couvrent les doublons, les fichiers invalides et le remplacement en mémoire. Pour essayer les deux types en démonstration, utiliser [local.txt](../../data/lists/blacklists/local.txt) et [minors.txt](../../data/lists/whitelists/minors.txt).
