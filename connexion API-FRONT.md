# Connexion API / Frontend

État du code du dépôt au 1er janvier 2027. Ce relevé est statique : il ne remplace pas un test sur la VM.

## Résultat

La liste des 30 opérations métier utilisées par Angular est implémentée côté FastAPI selon la [matrice de compatibilité](webapp/backend/docs/API_COMPATIBILITY.md). Les deux sondes supplémentaires `/api/health/live` et `/api/health/ready` sont également déclarées. L’ancien état « 13 routes sur 30 » de ce document n’est plus valable.

| Écran / fonction | Appels API | État actuel |
|---|---|---|
| `/stats` — Statistiques publiques | `GET /api/public/stats` | Implémenté, public |
| `/me` — Activité personnelle | `GET /api/me/activity` | Implémenté ; accès fermé par défaut, ouverture conditionnelle à une IP source isolée et vérifiée |
| `/login` / déconnexion | `POST /api/auth/login`, `POST /api/auth/logout` | Implémentés ; authentification et révocation de session |
| `/admin/dashboard` | `GET /api/admin/stats` | Implémenté ; session ADMIN requise |
| `/admin/logs` | `GET /api/admin/logs` | Implémenté ; session ADMIN requise |
| `/admin/lists` | CRUD listes, domaines et aperçu/confirmation d’import | Implémenté ; session ADMIN requise |
| `/admin/exceptions` | CRUD exceptions | Implémenté ; session ADMIN requise |
| `/admin/groups` | CRUD groupes et associations listes/groupes | Implémenté ; session ADMIN requise |
| `/admin/clients` | CRUD clients et affectations IP | Implémenté ; session ADMIN requise |

## Acheminement en production

Le navigateur appelle des URL relatives `/api/...`. Le Compose racine démarre Nginx, Angular et FastAPI ; Nginx sert le frontend et transmet `/api/` au backend sur `web_internal`. Le backend et PostgreSQL ne publient aucun port sur l’hôte. L’accès web se fait par HTTPS via l’adresse IP ou le nom défini dans `PUBLIC_HOST`.

Le Compose de développement est distinct : [`compose.dev.yml`](webapp/backend/compose.dev.yml) publie FastAPI uniquement sur `127.0.0.1:8000` et sert aux essais locaux/tunnel SSH.

## Points d’attention

- En mode `development`, certaines fonctions Angular utilisent encore des fournisseurs simulés. Le mode `production` compile les fournisseurs HTTP ; le mode `demo` est entièrement simulé.
- `/me` est fermé par défaut (`ACTIVITY_MODE=disabled`). Pour le mode `proxy`, Nginx écrase les en-têtes IP et FastAPI vérifie le pair proxy et les IP client explicitement autorisées. Ne pas autoriser une IP partagée par NAT : l’IP n’identifie pas un utilisateur.
- Les fichiers de zone DNS sont de la configuration Unbound modifiée manuellement ; l’édition des zones depuis l’interface n’est pas une fonctionnalité livrée.
- La CSP de production n’autorise pas `unsafe-inline` pour les scripts. Angular génère les hashes CSP du bootstrap ; Nginx utilise une directive `script-src` correspondante. `unsafe-inline` reste limité aux styles Angular.
- Les tests unitaires Angular et backend ne prouvent pas à eux seuls le routage réel, TLS, le pare-feu, la résolution DNS ni le comportement des navigateurs sur la VM. Effectuer la recette depuis [README.md](README.md) après chaque déploiement.
