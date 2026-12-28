# Vigie DNS — Compatibilité Angular et FastAPI

Les 30 couples méthode et chemin de la section 2 du contrat ont été vérifiés dans les services Angular de `origin/feature/frontend` au commit `ebadb30`.

Consulter la version analysée depuis la racine du dépôt, sans changer de branche.

```powershell
git show ebadb30:webapp/frontend/API-CONTRACT.md
```

Le contrat compare Angular au backend publié `4497c65`. En phase 7A, FastAPI expose 13 des 30 opérations Angular. Les 17 autres restent à développer. Les deux sondes de santé sont hors contrat.

## Lecture de la matrice

- **Appel codé** indique que le service TypeScript construit la requête. La colonne Intégration indique les parcours validés depuis le portail. Voir le [mode integration](../README.md#essais-avec-angular).
- **ADMIN** exige une session Bearer valide et le rôle exact `ADMIN`. **IP source** désigne un accès sans session limité à l’adresse observée par une chaîne de confiance vérifiée.
- **Tests API** concerne les tests du backend. **Intégration** désigne les essais de bout en bout avec Angular et l’API réelle.
- **Phase** identifie le lot de développement. Les statistiques publiques (3) et les lectures administratives internes (4A) précèdent les sessions (2). Le raccordement administratif en HTTP (4B) exige une authentification opérationnelle.

## Phases 2 à 7 — 15 appels Angular

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/login` | Public | 2D | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/auth/logout` | Bearer valide | 2E | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/public/stats` | Public | 3 | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/me/activity` | IP source | 5 | Appel codé | Absent | Absents | Non testée |
| GET | `/api/admin/stats` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/logs` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/lists` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| PATCH | `/api/admin/lists/{id}` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| DELETE | `/api/admin/lists/{id}` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/lists/{id}/domains` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists/{id}/domains` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| DELETE | `/api/admin/lists/{id}/domains/{domain_id}` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists/{id}/import/preview` | ADMIN | 7A | Appel codé | Implémenté | Réussis | Non testée |
| POST | `/api/admin/lists/{id}/import` | ADMIN | 7B | Appel codé | Absent | Absents | Non testée |

## Vérifications sur `ebadb30`

Sous Node, `normalizeUsername`, `validPassword`, `HttpAuthApi.login`, `AuthService.startSession` et `HttpAuthApi.logout` ont été exercés avec un adaptateur HTTP vers Uvicorn et PostgreSQL 17 jetables. La connexion a fourni les cinq champs attendus et un jeton vérifié en base. La déconnexion a donné `204` sans corps, puis `401` à la réutilisation. `toPublicStats` a accepté la réponse publique réelle.

En phase 4B, `toDashboard` et `readPage` ont accepté sous Node les réponses HTTP réelles avec et sans trafic, le domaine racine, les 24 tranches et des pages de 10, 1 et 0 entrée. Les deux routes ont refusé le jeton après déconnexion.

La recette manuelle du portail avec la VM Debian a confirmé les statistiques publiques, la session, le tableau de bord et les journaux.

En phase 6A, les méthodes de `HttpAdminListsService`, `readList`, `readLists` et `remoteUrl` ont été exercées sous Node avec un adaptateur HTTP vers l’API jetable. Le formulaire complet, l’interrupteur et la suppression sont compatibles à ce niveau.

En phase 6B, les méthodes `getDomains`, `addDomain` et `removeDomain` et les fonctions `normalizeDomain` et `readDomainPage` ont été testées sous Node avec le même type d’adaptateur vers Uvicorn. Les essais incluent la saisie Unicode, la recherche et les pages de 10, 1 et 0 entrée.

En 6C.2, la recette manuelle du portail en mode `integration` sur Debian a confirmé la gestion des listes et des domaines et les effets DNS sans redémarrage du proxy.

En 7A, `HttpAdminListsService.previewImport` a envoyé sous Node les formulaires sérialisés par `FormData` via un adaptateur HTTP vers Uvicorn. `readImportPreview` a accepté les réponses et les résultats concordent avec `parseDomains` et `demoPreview` sur quatre fichiers fictifs. L’essai en navigateur de l’aperçu reste à faire.

Depuis 6C.1, la création et le renommage sont limités côté backend à 255 points de code après normalisation (`422`). L’alignement Angular reste à convenir. Le [contrôle de la dernière whitelist](DECISIONS.md#gestion-des-listes) peut produire `409` lors d’une désactivation, d’une suppression de liste ou du retrait d’un domaine.

## Contrôles historiques sur `5adec12`

Sous Node, la méthode `AuthService.startSession` extraite de `5adec12` a accepté les cinq champs de la réponse HTTP réelle de connexion. Le jeton conservé correspond à celui vérifié par le backend sur PostgreSQL isolé. Le parcours complet a été vérifié ensuite avec `ebadb30`.

La méthode `HttpAuthApi.logout` du même commit a été testée sous Node avec un adaptateur HTTP vers Uvicorn. Le premier appel sans corps a reçu `204` sans contenu. La convention retenue est `401` pour une session déjà révoquée ou expirée. Angular efface la session locale avant l’appel et ne réessaie pas en cas de panne réseau.

La fonction TypeScript `toPublicStats` du commit `5adec12` a accepté la réponse HTTP réelle lors d’un contrôle sous Node. Les agrégats ont été vérifiés avec PostgreSQL. Les [conventions de calcul](DECISIONS.md) sont provisoires.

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
