# Vigie DNS — contrat provisoire entre Angular et FastAPI

**État du 26 décembre 2026 · À valider avec le responsable du backend.**

Les cinq premières routes décrivent les échanges attendus par les services Angular. Le dépôt ne contient pas encore le serveur FastAPI ni son schéma OpenAPI. Les codes de succès indiqués sont proposés pour l’intégration. Les exemples sont fictifs.

## 1. Routes attendues par Angular

| Méthode et chemin       | Appelant                   | Entrée                                  | Succès proposé                                                |
| ----------------------- | -------------------------- | --------------------------------------- | ------------------------------------------------------------- |
| `POST /api/auth/login`  | Connexion administrateur   | JSON `username`, `password`             | `200` avec identité et jeton                                  |
| `POST /api/auth/logout` | Déconnexion administrateur | En-tête `Authorization: Bearer <jeton>` | `204` sans corps                                              |
| `GET /api/public/stats` | Statistiques globales      | Aucune                                  | `200` avec agrégats ou `204`                                  |
| `GET /api/me/activity`  | Mon activité               | Aucune, IP déterminée par le serveur    | `200` avec profil, compteurs et historique ou `204`           |
| `GET /api/admin/stats`  | Tableau de bord            | En-tête `Authorization: Bearer <jeton>` | `200` avec compteurs, série, classements et requêtes ou `204` |

Les cinq URL sont fixes, sans paramètre de chemin ni de requête. Seule la connexion envoie un corps. Les statistiques publiques et l’activité personnelle sont accessibles sans session administrateur. Angular transmet le jeton uniquement pour le tableau de bord et la déconnexion.

### Transport et déploiement

- Les chemins commençant par `/api/` utilisent l’origine du navigateur. Les requêtes et réponses avec un corps utilisent `application/json` en UTF-8. Chaque appel expire côté Angular après 10 secondes.
- En production, servir le portail en HTTPS et acheminer `/api/` vers FastAPI via Nginx. Convenir de la conservation ou du retrait du préfixe pour éviter une duplication. Les erreurs de l’API doivent conserver leur statut HTTP, sans renvoyer le fichier `index.html` du portail. Voir [l’architecture du dépôt](../../docs/dns-proxy-guide.md).
- Aucun proxy local n’est déclaré dans [angular.json](angular.json). Un processus FastAPI sur un autre port ne recevra pas automatiquement les appels. Pour l’essai complet, servir la compilation de production derrière le même point d’entrée que FastAPI, ou prévoir un proxy local équivalent.
- Les trois `GET` utilisent `cache: 'no-store'` dans le client. Prévoir aussi `Cache-Control: no-store` côté serveur pour la session, l’activité personnelle et le tableau de bord. Exclure les mots de passe et les jetons des journaux.

### Choisir le mode de vérification

Commandes à exécuter dans `webapp/frontend`.

| Configuration | Commande                                | Connexion et déconnexion | `/stats` et `/me` | `/admin/dashboard` |
| ------------- | --------------------------------------- | ------------------------ | ----------------- | ------------------ |
| `development` | `npm.cmd start`                         | Simulées                 | HTTP              | Simulé             |
| `demo`        | `npm.cmd start -- --configuration demo` | Simulées                 | Simulées          | Simulé             |
| `production`  | `npm.cmd run build`                     | HTTP                     | HTTP              | HTTP               |

En développement, une connexion réussie ne valide donc pas FastAPI. Pour déployer, utiliser exclusivement la sortie `dist/frontend/browser` d’une compilation de production. Une erreur HTTP ne déclenche aucun repli sur des données de démonstration.

Les remplacements de fichiers isolent les données fictives dans [le fournisseur d’authentification](src/app/core/auth/auth.provider.development.ts), [le fournisseur du tableau de bord](src/app/features/admin/dashboard/admin-stats.provider.demo.ts), [le service des statistiques publiques](src/app/features/public/stats/public-stats.service.demo.ts) et [le service d’activité](src/app/features/public/my-activity/my-activity.service.demo.ts). Les composants et leurs modèles HTML affichent les valeurs reçues et l’indication du mode actif.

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

## 3. Statistiques et activité

### Règles communes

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

## 4. Erreurs et comportement attendu

L’interface exploite le statut HTTP. Elle n’affiche pas le détail brut du serveur. Pour les erreurs métier, on propose un objet JSON avec un message générique, par exemple pour `401`.

```json
{
  "detail": "Identifiants invalides."
}
```

| Situation                                                                 | Comportement côté Angular                                                                                                                                        |
| ------------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `401` ou `403` à la connexion                                             | Même message de refus. Aucune session ouverte.                                                                                                                   |
| `429` à la connexion                                                      | Invitation à patienter. Le client ne lit pas encore `Retry-After`.                                                                                               |
| `422` de validation, `5xx`, délai dépassé ou erreur réseau à la connexion | Service indisponible. Éviter de renvoyer les valeurs sensibles dans les [erreurs de validation FastAPI](https://fastapi.tiangolo.com/tutorial/handling-errors/). |
| Échec de lecture ou données invalides sur `/stats`                        | Message et nouvelle tentative possible. Les derniers agrégats valides restent visibles en cas d’échec de l’actualisation.                                        |
| Échec de lecture ou données invalides sur `/me`                           | Message et nouvelle tentative possible. L’activité précédente est retirée de l’écran.                                                                            |
| `401` sur `/api/admin/stats`                                              | Effacement de la session et retour à la connexion, sans appel de déconnexion.                                                                                    |
| `403` sur `/api/admin/stats`                                              | Retrait des données et message de droits insuffisants.                                                                                                           |
| Autre échec ou réponse invalide sur `/api/admin/stats`                    | Retrait des données et possibilité de réessayer.                                                                                                                 |
| Échec de déconnexion                                                      | Session locale effacée. Le client ne confirme pas la révocation distante.                                                                                        |

## 5. Pistes du PDF Personne 2 à arbitrer séparément

**Ces deux routes ne sont appelées par aucun service Angular actuel.** Les formats ci-dessous servent à la discussion. Les données détaillées d’administration nécessitent un jeton Bearer et un contrôle serveur du rôle `ADMIN`.

### POST /api/auth/refresh

Le PDF envisage un cookie de renouvellement, un corps JSON `{}` et une réponse `200` contenant `access_token` et `token_type`. Aucun paramètre d’URL.

```json
{
  "access_token": "nouveau-jeton-fictif",
  "token_type": "Bearer"
}
```

Cette piste nécessite une décision explicite sur le cookie, sa révocation, la protection des requêtes et la restauration de session. Pour réutiliser le service actuel, harmoniser la réponse avec les cinq champs de connexion. Aucune dépendance à cette route pour le premier raccordement.

### GET /api/admin/logs

Sans corps. Le PDF prévoit `limit=200` et cinq paramètres de requête facultatifs, `ip`, `domain`, `action` (`ALLOWED` ou `BLOCKED`), `reason` et `group_name`. Omettre les filtres vides. Confirmer limites, tri et pagination. Exemple de réponse `200` sous forme de tableau.

```json
[
  {
    "id": 42,
    "timestamp": "2026-12-26T10:13:52Z",
    "client_ip": "192.0.2.17",
    "domain": "publicite.example",
    "qtype": "A",
    "action": "BLOCKED",
    "reason": "blacklist:Publicite",
    "group_name": "Personnel"
  }
]
```

Les [routes de navigation administrateur](src/app/features/admin/admin.routes.ts) ne définissent aucun contrat HTTP. Les chemins, méthodes et schémas de gestion des listes, domaines, imports, exceptions, groupes et clients restent à concevoir. Le [schéma PostgreSQL](../../database/migrations/001_initial_schema.sql) fournit des noms et des contraintes, sans fixer cette interface.

## 6. Décisions avant le premier essai FastAPI

- [ ] **Routage** — fixer le préfixe transmis à FastAPI, les chemins sans barre finale et le point d’entrée local pour tester les cinq routes ensemble.
- [ ] **Authentification** — confirmer JSON, limites de saisie, rôle `ADMIN`, cinq champs de réponse, durée du jeton, révocation, limitation des tentatives et traitement des erreurs `401`, `403`, `422` et `429`.
- [ ] **Statistiques** — fixer la période, le fuseau, le sens des deux compteurs de filtrage et la convention de `block_rate`. Valider le schéma public sans donnée individuelle.
- [ ] **Activité** — vérifier la correspondance HTTP/DNS pour IPv4 et IPv6, les mandataires de confiance, les IP partagées, le groupe par défaut, le volume d’historique et la distinction entre absence de données et accès refusé.
- [ ] **Tableau de bord** — valider la fenêtre glissante de 24 heures, les tranches horaires, la définition des compteurs de configuration et la limite de cinq lignes par tableau. Vérifier les refus `401` et `403`.
- [ ] **Recette commune** — comparer ces exemples au schéma OpenAPI du backend. Tester une connexion suivie de la lecture du tableau de bord puis d’une déconnexion, les trois lectures vides, une panne, puis deux clients distincts dont les journaux ne doivent jamais être mélangés.

## 7. Vérifications reproductibles

Dans `webapp/frontend`, lancer les tests puis construire la version destinée à l’intégration.

```powershell
npm.cmd test -- --watch=false
npm.cmd run build -- --configuration production
```

Les tests avec `HttpTestingController` examinent les méthodes, les URL et le traitement des réponses dans [le service d’authentification](src/app/core/auth/auth.service.spec.ts), [la connexion](src/app/features/public/login/login.spec.ts), [les statistiques](src/app/features/public/stats/stats.spec.ts), [le tableau de bord](src/app/features/admin/dashboard/dashboard.spec.ts) et [l’activité](src/app/features/public/my-activity/my-activity.spec.ts). Ils simulent les réponses HTTP. L’isolation des données par FastAPI, le routage via Nginx et la révocation effective des jetons restent à vérifier avec le backend.
