# Vigie DNS — Compatibilité Angular et FastAPI

Les 30 couples méthode et chemin de la section 2 du contrat ont été vérifiés dans les services Angular de `origin/feature/frontend` au commit `ebadb30`.

Consulter la version analysée depuis la racine du dépôt, sans changer de branche.

```powershell
git show ebadb30:webapp/frontend/API-CONTRACT.md
```

Le contrat compare Angular au backend publié `4497c65`. Depuis, les phases 2E et 4B ont ajouté la déconnexion et les deux lectures administratives. FastAPI expose 5 des 30 opérations Angular. Les 25 autres restent à développer. Les deux sondes de santé sont hors contrat.

## Lecture de la matrice

- **Appel codé** indique que le service TypeScript construit la requête. Aucun parcours complet avec `ebadb30` n’a encore été validé. Voir le [mode integration](../README.md#essais-avec-angular).
- **ADMIN** exige une session Bearer valide et le rôle exact `ADMIN`. **IP source** désigne un accès sans session limité à l’adresse observée par une chaîne de confiance vérifiée.
- **Tests API** concerne les tests du backend. **Intégration** désigne les essais de bout en bout avec Angular et l’API réelle.
- **Phase** identifie le lot de développement. Les statistiques publiques (3) et les lectures administratives internes (4A) précèdent les sessions (2). Le raccordement administratif en HTTP (4B) exige une authentification opérationnelle.

## Phases 2 à 7 — 15 appels Angular

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/login` | Public | 2D | Appel codé | Implémenté | Réussis | Non testée |
| POST | `/api/auth/logout` | Bearer valide | 2E | Appel codé | Implémenté | Réussis | Non testée |
| GET | `/api/public/stats` | Public | 3 | Appel codé | Implémenté | Réussis | Non testée |
| GET | `/api/me/activity` | IP source | 5 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/stats` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Non testée |
| GET | `/api/admin/logs` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Non testée |
| GET | `/api/admin/lists` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| PATCH | `/api/admin/lists/{id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/lists/{id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/lists/{id}/domains` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/domains` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/lists/{id}/domains/{domain_id}` | ADMIN | 6 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/import/preview` | ADMIN | 7 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/lists/{id}/import` | ADMIN | 7 | Appel codé | Absent | Absents | Non testée |

## Vérifications sur `ebadb30`

Sous Node, `normalizeUsername`, `validPassword`, `HttpAuthApi.login`, `AuthService.startSession` et `HttpAuthApi.logout` ont été exercés avec un adaptateur HTTP vers Uvicorn et PostgreSQL 17 jetables. La connexion a fourni les cinq champs attendus et un jeton vérifié en base. La déconnexion a donné `204` sans corps, puis `401` à la réutilisation. `toPublicStats` a accepté la réponse publique réelle.

En phase 4B, `toDashboard` et `readPage` ont accepté sous Node les réponses HTTP réelles avec et sans trafic, le domaine racine, les 24 tranches et des pages de 10, 1 et 0 entrée. Les deux routes ont refusé le jeton après déconnexion.

La configuration `integration` et son proxy ont été examinés. Le formulaire, la navigation et le transport Angular dans un navigateur restent à tester.

## Contrôles historiques sur `5adec12`

Sous Node, la méthode `AuthService.startSession` extraite de `5adec12` a accepté les cinq champs de la réponse HTTP réelle de connexion. Le jeton conservé correspond à celui vérifié par le backend sur PostgreSQL isolé. Le parcours depuis le formulaire jusqu’au tableau de bord reste à tester après raccordement des routes administratives.

La méthode `HttpAuthApi.logout` du même commit a été testée sous Node avec un adaptateur HTTP vers Uvicorn. Le premier appel sans corps a reçu `204` sans contenu. La convention retenue est `401` pour une session déjà révoquée ou expirée. Angular efface la session locale avant l’appel et ne réessaie pas en cas de panne réseau.

La fonction TypeScript `toPublicStats` du commit `5adec12` a accepté la réponse HTTP réelle lors d’un contrôle sous Node. Les agrégats ont été vérifiés avec PostgreSQL. Le parcours depuis l’écran Angular reste à tester. Les [conventions de calcul](DECISIONS.md) sont provisoires.

En phase 4A, les fonctions TypeScript `toDashboard` et `readPage` du même commit ont accepté des données fictives sérialisées par Pydantic. Les deux chemins administratifs étaient alors absents d’OpenAPI et renvoyaient `404`.

## Phase 9 — 15 appels Angular

Les formats des exceptions, groupes, associations et clients servent de cible pour les développements FastAPI.

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| GET | `/api/admin/exceptions` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/exceptions` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| PATCH | `/api/admin/exceptions/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/exceptions/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/groups` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/groups` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| PATCH | `/api/admin/groups/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/groups/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/groups/{group_id}/lists` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| PUT | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/clients` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| POST | `/api/admin/clients` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| PATCH | `/api/admin/clients/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |
| DELETE | `/api/admin/clients/{id}` | ADMIN | 9 | Appel codé | Absent | Absents | Non testée |

## Renouvellement facultatif

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/refresh` | Cookie proposé | Hors V1 | Option | Absent | Absents | Non testée |

Le cookie de renouvellement figure uniquement dans la proposition du contrat. Aucune mise en œuvre n’est prévue en première version. Voir les [décisions](DECISIONS.md).
