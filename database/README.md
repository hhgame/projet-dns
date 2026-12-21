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

Le service ponctuel `list-importer` utilise le role `dns_backend`. Exemple :

```bash
docker compose run --rm list-importer \
  --file /app/lists/blacklists/local.txt \
  --name "Blacklist Locale" --type blacklist --group Default
```

Il accepte des domaines simples ou des lignes de type hosts, normalise les domaines IDNA en minuscules, valide le format et remplace atomiquement les domaines de la liste concernee. Les fichiers vides sont refuses. Une modification de fichier n'est pas prise en compte avant de relancer l'import.

## Migrations

Les migrations numerotees sont appliquees par le service `db-migrate`, avec le compte admin de migration. La migration initiale reprend aussi l'ancien nom de table `groups` et convertit les anciennes colonnes texte d'IP en type `INET`. Ne supprimez pas le volume PostgreSQL pour appliquer une evolution : ajoutez une nouvelle migration numerotee, puis executez `docker compose run --rm db-migrate`.
