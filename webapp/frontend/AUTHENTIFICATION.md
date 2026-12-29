# Connexion administrateur de Vigie DNS

**Contrat provisoire à valider avec le responsable du backend.** Les routes HTTP ci-dessous sont celles qu’attend le frontend. Le backend reste à intégrer.

## Essayer la simulation locale

1. Dans `webapp/frontend`, exécuter `npm start` et ouvrir [la connexion](http://localhost:4200/login).
2. Vérifier la mention « Simulation locale · Développement ». Utiliser **uniquement** le compte fictif `admin` avec le mot de passe `Vigie-Demo-21!`.
3. Vérifier l’ouverture de `/admin/dashboard`. Les six rubriques de la barre latérale restent provisoires.
4. Cliquer sur **Se déconnecter**. Une nouvelle tentative d’accès à `/admin/logs` doit ramener à `/login`.

La session simulée dure 15 minutes et ne fait aucun appel HTTP d’authentification. Un rechargement supprime la session. Un mot de passe erroné d’au moins huit caractères permet de tester le refus de connexion.

Le fournisseur par défaut dans `src/app/core/auth/auth.provider.ts` utilise `HttpAuthApi`. Les configurations `development` et `demo` d’[Angular CLI](https://angular.dev/tools/cli/environments) le remplacent par `auth.provider.development.ts`. La simulation vérifie aussi `isDevMode()`. Déployer uniquement la compilation de production obtenue avec `npm run build`. En production, une API absente ou une réponse invalide laisse l’accès fermé. Ne créer aucun compte de démonstration sur le serveur.

Le [contrat d’interface Angular et FastAPI](API-CONTRACT.md) décrit les trois configurations et les routes attendues par le portail.

## Contrat HTTP proposé

Le frontend appelle des URL relatives sur la même origine, en HTTPS en production. Le serveur doit acheminer `/api/` vers l’API sans renvoyer la page HTML d’Angular. Les deux appels ont un délai maximal de 10 secondes côté client.

### Ouverture de session

`POST /api/auth/login` avec `Content-Type: application/json`, sans en-tête d’autorisation.

```json
{
  "username": "operateur",
  "password": "<mot de passe saisi>"
}
```

Le formulaire exige un identifiant de 3 à 64 caractères après suppression des espaces aux extrémités. Le mot de passe doit comporter de 8 à 128 caractères. Il est transmis sans transformation. Le serveur doit vérifier les entrées, les identifiants du compte applicatif et ses droits d’administration. Les identifiants des rôles PostgreSQL restent exclusivement côté serveur.

En cas de succès, renvoyer `200 OK`, `Content-Type: application/json` et `Cache-Control: no-store`.

```json
{
  "username": "operateur",
  "role": "ADMIN",
  "token_type": "Bearer",
  "access_token": "<jeton>",
  "expires_in": 900
}
```

Tous les champs sont requis. Le frontend accepte uniquement le rôle `ADMIN` et le type `Bearer`. Il traite le jeton comme une chaîne non vide sans espaces, sans en interpréter le contenu. La durée `expires_in` est un entier en secondes compris entre 1 et 86 400. La valeur proposée est de 900 secondes.

| Résultat                                                           | Comportement du formulaire                                                                           |
| ------------------------------------------------------------------ | ---------------------------------------------------------------------------------------------------- |
| `401` ou `403`                                                     | Même message pour des identifiants invalides ou un accès refusé, sans révéler l’existence du compte. |
| `429`                                                              | Demande de patienter avant une nouvelle tentative.                                                   |
| Autre erreur, délai dépassé, panne réseau ou réponse inexploitable | Message d’indisponibilité du service.                                                                |

Le frontend n’affiche aucun détail technique renvoyé par le serveur. Le backend doit [limiter les tentatives de connexion](https://cheatsheetseries.owasp.org/cheatsheets/Authentication_Cheat_Sheet.html) et exclure mots de passe et jetons des journaux.

### Fermeture de session

`POST /api/auth/logout` sans corps, avec `Authorization: Bearer <jeton>`. Le serveur doit révoquer le jeton et renvoyer `204 No Content`. Une nouvelle demande de révocation du même jeton doit laisser la session fermée.

Le frontend efface immédiatement sa session et revient à `/login`, même si la requête échoue. En cas d’échec, la révocation serveur reste incertaine jusqu’à l’expiration du jeton.

## Durée de vie et responsabilités

- Le champ du mot de passe est vidé dès l’envoi. Le service conserve le jeton en mémoire dans l’onglet. L’application n’écrit aucun secret dans [le stockage du navigateur](https://cheatsheetseries.owasp.org/cheatsheets/HTML5_Security_Cheat_Sheet.html).
- Un nouvel onglet ou un rechargement exige une nouvelle connexion. Ces actions ne révoquent pas le jeton côté serveur. Aucun renouvellement automatique n’est prévu à cette étape.
- À expiration, le frontend supprime la session et redirige l’utilisateur vers `/login` s’il consulte l’administration.
- Les [guards Angular](https://angular.dev/guide/routing/route-guards) contrôlent la navigation. Le backend doit vérifier sur chaque future requête d’administration la validité du jeton, son expiration, sa révocation et les droits du compte, indépendamment du rôle affiché dans le navigateur.

## Points à confirmer avec le backend

- Chemins des deux routes, noms des champs, casse du rôle et codes HTTP.
- Règles de longueur et de normalisation des identifiants et mots de passe des comptes existants.
- Durée de vie des jetons, mécanisme de révocation et éventuel besoin de renouvellement.
- Limitation des tentatives et délai de nouvelle tentative en cas de réponse `429`.
