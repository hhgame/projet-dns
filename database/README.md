# Contrat PostgreSQL pour le backend

## Connexion et droits

Dans Docker, le backend se connecte a `database:5432` avec la base `${DB_NAME}`, l'utilisateur `dns_backend` et le secret `${DB_BACKEND_PASSWORD}`. Il doit rejoindre `db_internal` pour la base et `web_internal` pour communiquer avec Nginx. Nginx ne doit rejoindre que `web_internal`. Aucun port PostgreSQL n'est publie sur l'hote.

Le role `dns_backend` peut creer, lire, modifier et supprimer la configuration (groupes, clients, listes, domaines et exceptions), ajouter des lignes d'historique d'import et lire les journaux DNS. Il ne peut pas modifier les journaux DNS ni administrer les roles PostgreSQL. `dns_proxy` ne peut que lire la configuration et inserer les journaux.

## Tables et invariants

- `dns_groups`: `id`, `name`, `mode` (`blacklist` ou `whitelist`), `is_default`, `created_at`, `updated_at`. Une seule ligne peut avoir `is_default = TRUE`.
- `clients`: `id`, `ip_address` (`INET`), `name`, `group_id`, `created_at`, `updated_at`. Une IP source est associee a un seul groupe.
- `lists`: `id`, `name`, `list_type`, `source_type` (`local` ou `remote`), `source_url`, `enabled`, `created_at`, `updated_at`.
- `domains`: `id`, `list_id`, `domain`. Le domaine doit etre en minuscules, sans point final; il doit etre unique dans sa liste.
- `group_lists`: relation plusieurs-a-plusieurs entre groupes et listes. Seules les listes associees au groupe sont appliquees.
- `exceptions`: `id`, `list_id`, `domain`. Un `list_id` nul signifie que l'exception s'applique a toutes les blacklists.
- `query_logs`: `id`, `timestamp`, `client_ip`, `group_id`, `domain`, `qtype`, `action`, `reason`, `group_name`, `matched_list_id`, `matched_list_name`. Les noms sont conserves comme instantanes pour garder le contexte si une liste ou un groupe est ensuite renomme ou supprime.
- `list_imports`: `id`, `list_id`, `source_name`, `imported_domains`, `imported_at`, `performed_by`.

Le proxy utilise l'IP source pour choisir le groupe. Sans correspondance client, il prend le groupe par defaut. En mode blacklist, une correspondance dans une liste active bloque le domaine sauf exception. En mode whitelist, seuls les domaines d'une liste blanche active rattachee au groupe sont autorises. La correspondance inclut le domaine et ses sous-domaines.

Le schema cree les profils d'exemple `Default` (blacklist) et `Mineurs` (whitelist), avec une liste locale pour chacun. Les IP des clients restent a enregistrer par le backend.

## Imports de fichiers locaux

Le service ponctuel `list-importer` utilise le rôle `dns_importer`. Les nouveaux imports portent ce nom dans `list_imports.performed_by`. L’historique existant est conservé.

```bash
docker compose run --rm list-importer \
  --file /app/lists/blacklists/local.txt \
  --name "Blacklist Locale" --type blacklist --group Default
```

Il accepte des domaines simples ou des lignes de type hosts, normalise les domaines IDNA en minuscules, valide le format et remplace atomiquement les domaines de la liste concernee. Les fichiers vides sont refuses. Une modification de fichier n'est pas prise en compte avant de relancer l'import.

## Migrations

Le service `db-migrate` utilise le compte de migration. À chaque lancement, [migrate.sh](migrations/migrate.sh) vérifie que les cinq mots de passe sont distincts, puis prépare les rôles, leurs mots de passe et les droits de connexion dans une première transaction. Les rôles sont communs au cluster PostgreSQL.

Pour les quatre rôles applicatifs, fournir des secrets sur une seule ligne, sans CR ni LF. Un [ALTER ROLE avec un mot de passe en clair](https://www.postgresql.org/docs/17/sql-alterrole.html) peut exposer celui-ci dans les traces SQL. Le lanceur utilise désormais [\password de psql 17](https://www.postgresql.org/docs/17/app-psql.html) avec SCRAM-SHA-256 imposé dans la transaction. Le client lit les réponses sur un tube distinct du SQL et transmet au serveur le vérificateur SCRAM. L’image `postgres:17-alpine` fournit `setsid` pour éviter toute saisie au terminal.

La journalisation reste active. Les traces SQL détaillées peuvent contenir les vérificateurs SCRAM, qui restent sensibles. Limiter l’accès aux journaux et à l’environnement du conteneur, éviter le traçage shell et renouveler les secrets si des traces antérieures ont pu les exposer. Cette mesure ne chiffre pas le reste des échanges SQL.

Le lanceur prépare ensuite `public.schema_migrations` et exécute les fichiers numérotés absents de cette table. La [migration 002](migrations/002_admin_auth.sql) crée le schéma `auth`, ses deux tables, les index et les droits sur les objets, puis enregistre sa version dans une même transaction. **Si 002 échoue, les nouveaux mots de passe restent en vigueur.** Corriger la cause et relancer le service avec les mêmes secrets. Conserver le volume et la migration 001.

Avant de changer les mots de passe, le lanceur vérifie les attributs et appartenances des rôles et certains droits sensibles sur les objets déjà présents, même si 002 est enregistrée. Il contrôle les journaux, les clients, les exceptions, le schéma `auth`, les comptes et les sessions. Ces vérifications couvrent aussi les droits accordés à `PUBLIC` ou [limités à une colonne](https://www.postgresql.org/docs/17/functions-info.html#FUNCTIONS-INFO-ACCESS-TABLE).

En cas de refus, relever le rôle et l’objet indiqués, puis faire examiner le droit par le responsable PostgreSQL avant de relancer. Le lanceur ne retire pas ces droits automatiquement.

### Droits après 002

| Rôle | Droits utiles |
|---|---|
| `dns_proxy` | Lecture des règles DNS et insertion des journaux, sans accès à `auth`. |
| `dns_importer` | Lecture des groupes, création et mise à jour des listes, remplacement des domaines, ajout des associations et de l’historique. Aucun accès aux clients, exceptions, journaux ou comptes. |
| `dns_backend` | Droits DNS de 001, lecture des champs de connexion de `auth.admin_users`, lecture et création de sessions, mise à jour de `revoked_at` uniquement. |
| `dns_admin_cli` | Insertion de `username` et `password_hash` dans `auth.admin_users`, sans lecture des comptes ni accès aux sessions ou aux données DNS. |

La migration ne crée aucun administrateur. Les identifiants sont uniques et normalisés en minuscules ASCII. Les sessions référencent un compte et stockent une empreinte de 32 octets, une échéance et une éventuelle date de révocation. La CLI et les routes de connexion seront développées séparément.

### Mise à jour vers 002

1. Sauvegarder la base. Terminer les imports et arrêter les anciens clients `dns_backend`, y compris l’API. Vérifier la fermeture de leurs connexions, qui survivent à une rotation de mot de passe.
2. Conserver le fichier `.env` local. Ajouter `DB_IMPORTER_PASSWORD` et `DB_ADMIN_CLI_PASSWORD`, puis **renouveler `DB_BACKEND_PASSWORD`** car l’ancien secret était partagé. Utiliser trois nouvelles valeurs distinctes entre elles et des deux autres mots de passe SQL. Conserver `DB_PASSWORD` et `DB_PROXY_PASSWORD`. Ne communiquer aucune valeur.
3. Depuis la racine, exécuter `docker compose config --quiet`, puis `docker compose run --rm db-migrate`. Les deux nouvelles variables sont obligatoires dès la lecture du Compose, même sans import ni CLI. Vérifier le succès de `002_admin_auth`.
4. Recréer le conteneur de l’API avec sa nouvelle configuration selon le [guide backend](../webapp/backend/README.md). Vérifier la disponibilité SQL, les statistiques et le filtrage DNS avant de reprendre les imports avec la configuration à jour.

### Coexistence avec les branches en 001

**Changer de branche ne change pas le volume PostgreSQL du projet Compose.** Une ancienne branche peut réutiliser `postgres_data` déjà migré, réinitialiser le mot de passe de `dns_backend` et donner à son `list-importer` les droits de l’API sur les comptes et les sessions. Revenir au code 001 ne désinstalle pas 002.

Avant de changer de branche, terminer les imports et arrêter les services du projet concerné. Ne jamais lancer l’ancien Compose, son lanceur de migrations ou son importeur contre une base passée en 002. Pour travailler sur les deux versions, utiliser des [noms de projet distincts](https://docs.docker.com/compose/how-tos/project-name/) et deux fichiers de configuration privés hors dépôt, avec des secrets différents. Exécuter chaque commande de vérification depuis la branche correspondante.

```bash
docker compose -p vigie-001 --env-file ../vigie-001.env config --quiet
docker compose -p vigie-002 --env-file ../vigie-002.env config --quiet
```

Garder les mêmes options `-p` et `--env-file` pour chaque commande du projet. Vérifier qu’aucune variable du terminal ne surcharge les valeurs choisies. Un nom de projet neuf crée un volume séparé au démarrage. Conserver le nom d’origine pour retrouver le volume existant, sans le renommer ni le supprimer. Éviter de publier les mêmes ports simultanément.
