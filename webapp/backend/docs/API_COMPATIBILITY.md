# Vigie DNS — Compatibilité Angular et FastAPI

Les 30 couples méthode et chemin de la section 2 du contrat ont été vérifiés dans les services Angular de `origin/feature/frontend` au commit `ebadb30`.

Consulter la version analysée depuis la racine du dépôt, sans changer de branche.

```powershell
git show ebadb30:webapp/frontend/API-CONTRACT.md
```

La version du contrat citait le backend `4497c65`. Les 30 opérations métier sont maintenant implémentées. Avec les deux sondes hors contrat, OpenAPI compte 32 opérations sur 22 chemins. L’activité personnelle reste fermée par défaut.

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
| GET | `/api/me/activity` | IP source | 5 | Appel codé | Implémenté, fermé par défaut | Réussis | Deux postes réels à vérifier |
| GET | `/api/admin/stats` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/logs` | ADMIN | 4A / 4B | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/lists` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| PATCH | `/api/admin/lists/{id}` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| DELETE | `/api/admin/lists/{id}` | ADMIN | 6A | Appel codé | Implémenté | Réussis | Validée sur VM |
| GET | `/api/admin/lists/{id}/domains` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists/{id}/domains` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| DELETE | `/api/admin/lists/{id}/domains/{domain_id}` | ADMIN | 6B | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists/{id}/import/preview` | ADMIN | 7A | Appel codé | Implémenté | Réussis | Validée sur VM |
| POST | `/api/admin/lists/{id}/import` | ADMIN | 7B | Appel codé | Implémenté | Réussis | Validée sur VM |

## Activité personnelle

Les fichiers de cette fonctionnalité et le contrat sont identiques sur `origin/feature/frontend` (`ebadb30`) et `origin/develop` (`9ffb45e`). Sous Node, `MyActivityService.getActivity` et `toActivity` ont traité les réponses d’Uvicorn et PostgreSQL 17 jetables via un adaptateur HTTP. Deux sources autorisées ont obtenu des historiques distincts. Une troisième a reçu `403`. Les en-têtes de transfert ont été refusés et un sélecteur d’adresse a reçu `422`.

`ActivityHistory` avec les signaux Angular a filtré localement les domaines et les décisions, paginé par 10 et réinitialisé la page sans appel supplémentaire. La recherche porte sur les 100 décisions reçues au maximum. Le taux est recalculé par Angular à partir des compteurs complets, sur 24 heures à titre provisoire.

La source est contrôlée en premier (`403`), puis l’absence de paramètres et de corps (`422`). OpenAPI décrit pour `403`, `422`, `500` et `503` un objet JSON avec le seul champ texte `detail`.

Sans trafic, l’API conserve le profil et renvoie `200`, des zéros et `logs: []`, sans `block_rate`. Le portail tolère aussi `204`, que le serveur n’émet pas. Restent à valider le navigateur et la concordance des sources HTTP et DNS sur plusieurs postes. Voir les [conditions d’ouverture](../README.md#conditions-douverture).

## Vérifications sur `ebadb30`

Sous Node, `normalizeUsername`, `validPassword`, `HttpAuthApi.login`, `AuthService.startSession` et `HttpAuthApi.logout` ont été exercés avec un adaptateur HTTP vers Uvicorn et PostgreSQL 17 jetables. La connexion a fourni les cinq champs attendus et un jeton vérifié en base. La déconnexion a donné `204` sans corps, puis `401` à la réutilisation. `toPublicStats` a accepté la réponse publique réelle.

En phase 4B, `toDashboard` et `readPage` ont accepté sous Node les réponses HTTP réelles avec et sans trafic, le domaine racine, les 24 tranches et des pages de 10, 1 et 0 entrée. Les deux routes ont refusé le jeton après déconnexion.

La recette manuelle du portail avec la VM Debian a confirmé les statistiques publiques, la session, le tableau de bord et les journaux.

En phase 6A, les méthodes de `HttpAdminListsService`, `readList`, `readLists` et `remoteUrl` ont été exercées sous Node avec un adaptateur HTTP vers l’API jetable. Le formulaire complet, l’interrupteur et la suppression sont compatibles à ce niveau.

En phase 6B, les méthodes `getDomains`, `addDomain` et `removeDomain` et les fonctions `normalizeDomain` et `readDomainPage` ont été testées sous Node avec le même type d’adaptateur vers Uvicorn. Les essais incluent la saisie Unicode, la recherche et les pages de 10, 1 et 0 entrée.

En 6C.2, la recette manuelle du portail en mode `integration` sur Debian a confirmé la gestion des listes et des domaines et les effets DNS sans redémarrage du proxy.

En 7A, `HttpAdminListsService.previewImport` a envoyé sous Node les formulaires sérialisés par `FormData` via un adaptateur HTTP vers Uvicorn. `readImportPreview` a accepté les réponses et les résultats concordent avec `parseDomains` et `demoPreview` sur quatre fichiers fictifs.

En 7B, le même fichier `File` a été envoyé par `previewImport` puis `replaceDomains` pour une blacklist et une whitelist. Sous Node, les formulaires réels ont été transmis à Uvicorn par un adaptateur HTTP. `readList` a accepté la réponse et `getDomains` a retrouvé les domaines prévisualisés.

Pour la confirmation, `group_id` comporte 1 à 16 chiffres ASCII, de 1 à 9 007 199 254 740 991 inclus, avec zéros initiaux possibles. Un format ou une valeur hors limites donne `422`. Un ID valide dont le groupe a disparu ou dont le mode ne correspond plus donne `409`. Le contrat ne permet pas de distinguer ces changements d’une sélection initialement incompatible. Voir les [limites des imports](DECISIONS.md#imports-de-domaines).

En 7C.2, le parcours TypeScript sous Node a été rejoué pour les deux types avec un nom de fichier Unicode contenant un point-virgule. Les deux opérations ont refusé le même nom avec deux-points (`422`). Les [règles du nom de fichier](../README.md#prévisualiser-un-import) sont communes. Un domaine dépassant les bornes avant IDNA donne `invalid_domain` dans l’aperçu (`200`) et `422` à l’ajout ou à la confirmation.

Depuis 6C.1, la création et le renommage sont limités côté backend à 255 points de code après normalisation (`422`). L’alignement Angular reste à convenir. Le [contrôle de la dernière whitelist](DECISIONS.md#gestion-des-listes) peut produire `409` lors d’une désactivation, d’une suppression de liste ou du retrait d’un domaine.

Lors de la recette 7C.3 sur Debian, le portail a prévisualisé et confirmé les imports, détecté les doublons et les fichiers invalides et permis de vérifier le filtrage DNS sans redémarrage.

## Contrôles historiques sur `5adec12`

Sous Node, la méthode `AuthService.startSession` extraite de `5adec12` a accepté les cinq champs de la réponse HTTP réelle de connexion. Le jeton conservé correspond à celui vérifié par le backend sur PostgreSQL isolé. Le parcours complet a été vérifié ensuite avec `ebadb30`.

La méthode `HttpAuthApi.logout` du même commit a été testée sous Node avec un adaptateur HTTP vers Uvicorn. Le premier appel sans corps a reçu `204` sans contenu. La convention retenue est `401` pour une session déjà révoquée ou expirée. Angular efface la session locale avant l’appel et ne réessaie pas en cas de panne réseau.

La fonction TypeScript `toPublicStats` du commit `5adec12` a accepté la réponse HTTP réelle lors d’un contrôle sous Node. Les agrégats ont été vérifiés avec PostgreSQL. Les [conventions de calcul](DECISIONS.md) sont provisoires.

En phase 4A, les fonctions TypeScript `toDashboard` et `readPage` du même commit ont accepté des données fictives sérialisées par Pydantic. Les deux chemins administratifs étaient alors absents d’OpenAPI et renvoyaient `404`.

## Phase 9 — 15 appels Angular

Le contrat et le code Angular administratif sont identiques sur `origin/feature/frontend` (`ebadb30`) et `origin/develop` (`9ffb45e`). Sous Node, `HttpAdminExceptionsService`, `HttpAdminGroupsService` et `HttpAdminClientsService` ont exercé les 15 opérations avec leurs modèles et RxJS 7.8.2. Un adaptateur remplaçait `HttpClient` pour joindre Uvicorn et PostgreSQL 17 jetables. La recette fonctionnelle dans le portail sur Debian a ensuite confirmé les parcours de gestion. La mention « Parcours sur VM » couvre les usages rapportés, sans attester chaque variante ni la concurrence du proxy.

**Contrôles de compatibilité 9D** — Les trois services ont rejoué les 15 appels sous Node. Les validateurs ont accepté le nom de 255 points de code et les adresses canoniques. Les requêtes réelles ont confirmé le refus du nom à 256 (`422`), la priorité de la fiche absente (`404`) et les conflits d’affectation ou d’IP (`409`). Les corps d’erreur conservent le seul champ `detail`.

- **Groupes** — Après `trim()`, le backend refuse les mêmes contrôles ASCII que le formulaire et limite les créations et renommages à 255 points de code. Aligner cette borne dans le portail en tenant compte des caractères hors du plan multilingue de base.
- **Conflits** — Un `409` peut aussi être temporaire lors d’un retrait de whitelist. Pour les clients, le portail présente tout `409` comme un doublon d’IP, y compris si le groupe est inutilisable. Prévoir un message général ou convenir d’un code avec Yasmine avant toute extension du contrat.
- **Requêtes** — Pour les écritures JSON de configuration, le backend refuse les propriétés répétées ou un corps de plus de 64 Kio avec `422`. Les appels multipart restent inchangés.

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| GET | `/api/admin/exceptions` | ADMIN | 9A | Appel codé | Implémenté | Réussis | Parcours sur VM |
| POST | `/api/admin/exceptions` | ADMIN | 9A | Appel codé | Implémenté | Réussis | Parcours sur VM |
| PATCH | `/api/admin/exceptions/{id}` | ADMIN | 9A | Appel codé | Implémenté | Réussis | Non confirmée |
| DELETE | `/api/admin/exceptions/{id}` | ADMIN | 9A | Appel codé | Implémenté | Réussis | Parcours sur VM |
| GET | `/api/admin/groups` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| POST | `/api/admin/groups` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| PATCH | `/api/admin/groups/{id}` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| DELETE | `/api/admin/groups/{id}` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| GET | `/api/admin/groups/{group_id}/lists` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| PUT | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Parcours sur VM |
| DELETE | `/api/admin/groups/{group_id}/lists/{list_id}` | ADMIN | 9B | Appel codé | Implémenté | Réussis | Non confirmée |
| GET | `/api/admin/clients` | ADMIN | 9C | Appel codé | Implémenté | Réussis | Parcours sur VM |
| POST | `/api/admin/clients` | ADMIN | 9C | Appel codé | Implémenté | Réussis | Parcours sur VM |
| PATCH | `/api/admin/clients/{id}` | ADMIN | 9C | Appel codé | Implémenté | Réussis | Parcours sur VM |
| DELETE | `/api/admin/clients/{id}` | ADMIN | 9C | Appel codé | Implémenté | Réussis | Parcours sur VM |

## Renouvellement facultatif

| Méthode | Chemin | Accès | Phase | Frontend | Backend | Tests API | Intégration |
|---|---|---|---|---|---|---|---|
| POST | `/api/auth/refresh` | Cookie proposé | Hors V1 | Option | Absent | Absents | Non testée |

Le cookie de renouvellement figure uniquement dans la proposition du contrat. Aucune mise en œuvre n’est prévue en première version. Voir les [décisions](DECISIONS.md).
