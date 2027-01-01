# Frontend Angular

Portail Angular 21 pour les statistiques, l’activité personnelle conditionnelle et l’administration DNS. Le contrat des appels est dans [API-CONTRACT.md](API-CONTRACT.md) ; l’état des opérations FastAPI et des tests est dans [API_COMPATIBILITY.md](../backend/docs/API_COMPATIBILITY.md).

## Développement

Depuis `webapp/frontend`, installer les dépendances avec `npm ci`, puis lancer :

```powershell
npm.cmd start
```

Le profil `development` simule la connexion et le tableau de bord, tandis que certaines pages publiques font des appels HTTP. Pour utiliser l’API réelle, préparer FastAPI sur la VM avec le [Compose de développement](../backend/compose.dev.yml), puis depuis la racine du dépôt exécuter `.\scripts\start-frontend.ps1`. Le script ouvre un tunnel SSH vers le backend de développement et lance Angular en mode `integration` sur `http://localhost:4200`. Il ne sert pas au portail de production.

Le profil `demo` fournit les fonctions simulées et ne persiste pas les changements en base :

```powershell
npm.cmd start -- --configuration demo
```

## Production

Depuis ce dossier, vérifier la compilation et les tests :

```powershell
npm ci
npm run build
npm test -- --watch=false
```

La sortie web est `dist/frontend/browser`. Le Dockerfile de production compile cette sortie puis la copie dans l’image Nginx ; les URL `/api/...` restent relatives et sont transmises à FastAPI par Nginx. Utiliser uniquement le build de production, pas les profils `development` ou `demo`.

La configuration de production active Angular `autoCsp`. Un script d’assemblage extrait les hashes du bootstrap généré et produit la directive Nginx restrictive `script-src`, sans `'unsafe-inline'`. La politique distincte `style-src` autorise les styles en ligne nécessaires aux styles de composants Angular ; elle n’autorise pas les scripts ou attributs d’événements en ligne. Voir [nginx/default.conf.template](../../nginx/default.conf.template) et [le guide de déploiement](../../README.md#déploiement-et-accès-au-site).
