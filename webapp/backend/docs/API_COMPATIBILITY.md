# Vigie DNS — Compatibilité Angular et FastAPI

Référence du 26 décembre 2026 sur `origin/feature/frontend` au commit `5adec12e811674226aee404631baac2f2c77487c`. Le contrat cite le code Angular `082bd53`. Seul le document contractuel a changé entre ces deux commits.

Consulter la version analysée depuis la racine du dépôt, sans changer de branche.

```powershell
git show 5adec12:webapp/frontend/API-CONTRACT.md
```

Les sections 2 à 5 du contrat décrivent les appels codés et la section 6 les propositions. Les services et modèles Angular correspondants se trouvent sous `webapp/frontend/src/app/` au même commit.

## Lecture de la matrice

- **Appel codé** indique qu’Angular sait émettre la requête en production. Le développement simule notamment la connexion et le tableau de bord. Le mode démo simule les services.
- **ADMIN** exige une session Bearer valide et le rôle exact `ADMIN`. **IP source** désigne un accès sans session limité à l’adresse observée par une chaîne de confiance vérifiée.
- **Tests API** concerne les tests du backend. **Intégration** désigne les essais de bout en bout avec Angular et l’API réelle.
- **Phase** identifie le lot de développement. Les statistiques publiques (3) et les lectures administratives internes (4A) précèdent les sessions (2). Le raccordement administratif en HTTP (4B) exige une authentification opérationnelle.

## 15 opérations codées dans Angular

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/login` | Public | 2D | Appel codé | Implémenté | Réussis | Validation TypeScript réussie, écran à tester |
| POST | `/api/auth/logout` | Bearer valide | 2E | Appel codé | Absent | Absents | Non testée |
| GET | `/api/public/stats` | Public | 3 | Appel codé | Implémenté | Réussis | Non testée |
| GET | `/api/me/activity` | IP source | 5 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/stats` | ADMIN | 4A / 4B | Appel codé | Lecture interne prête | Modèles et SQL validés | HTTP à raccorder |
| GET | `/api/admin/logs` | ADMIN | 4A / 4B | Appel codé | Lecture interne prête | Modèles et SQL validés | HTTP à raccorder |
| GET | `/api/admin/lists` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| PATCH | `/api/admin/lists/{id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/lists/{id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/lists/{id}/domains` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/domains` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/lists/{id}/domains/{domain_id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/import/preview` | ADMIN | 7 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/import` | ADMIN | 7 | Appel codé | Absent | Absents | Non testée |

Sous Node, la méthode `AuthService.startSession` extraite de `5adec12` a accepté les cinq champs de la réponse HTTP réelle de connexion. Le jeton conservé correspond à celui vérifié par le backend sur PostgreSQL isolé. Le parcours depuis le formulaire jusqu’au tableau de bord reste à tester après raccordement des routes administratives.

La fonction TypeScript `toPublicStats` du commit `5adec12` a accepté la réponse HTTP réelle lors d’un contrôle sous Node. Les agrégats ont été vérifiés avec PostgreSQL. Le parcours depuis l’écran Angular reste à tester. Les [conventions de calcul](DECISIONS.md) sont provisoires.

En phase 4A, les fonctions TypeScript `toDashboard` et `readPage` du même commit ont accepté des données fictives sérialisées par Pydantic. Les chemins administratifs sont absents d’OpenAPI et renvoient `404`. Après la phase 2, la phase 4B devra contrôler la session et le rôle `ADMIN` avant tout accès SQL, puis tester les réponses HTTP et le parcours Angular.

## 15 opérations administratives proposées

Les services Angular ne les appellent pas encore. Le contrat reste à valider avec Yasmine.

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| GET | `/api/admin/exceptions` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| POST | `/api/admin/exceptions` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| PATCH | `/api/admin/exceptions/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| DELETE | `/api/admin/exceptions/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| GET | `/api/admin/groups` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| POST | `/api/admin/groups` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| PATCH | `/api/admin/groups/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| DELETE | `/api/admin/groups/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| GET | `/api/admin/groups/{group_id}/lists` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| PUT | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| DELETE | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| GET | `/api/admin/clients` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| POST | `/api/admin/clients` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| PATCH | `/api/admin/clients/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |
| DELETE | `/api/admin/clients/{id}` | ADMIN | 9 | Proposé | Absent | Absents | Non testée |

## Renouvellement facultatif

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/refresh` | Cookie proposé | Hors V1 | Option | Absent | Absents | Non testée |

Le cookie de renouvellement figure uniquement dans la proposition du contrat. Aucune mise en œuvre n’est prévue en première version. Voir les [décisions](DECISIONS.md).
