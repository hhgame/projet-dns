# Guide d'integration DNS Proxy

Ce guide est destine aux personnes qui developpent le backend, le frontend et Nginx. Il decrit les composants du depot, leurs contrats et les fonctions qui restent à concevoir.

## 1. Vue d'ensemble

```mermaid
flowchart LR
    DNSClient["Client DNS<br/>UDP/TCP 53"] -->|requete DNS| Proxy["dns-proxy<br/>Python"]
    Proxy -->|SELECT regles<br/>INSERT journal| DB[("PostgreSQL<br/>volume persistant")]
    Proxy -->|si autorisee| Unbound["Unbound<br/>cache et transfert"]
    Unbound -->|zone locale| Zone["lab.home.arpa.zone"]
    Unbound -->|cache miss| Upstream["DNS upstream<br/>1.1.1.1 / 9.9.9.9"]

    Browser["Navigateur"] -->|HTTPS 443| Nginx["Nginx<br/>frontend + proxy API"]
    Nginx -->|fichiers statiques| Frontend["Angular"]
    Nginx -->|/api/*| Backend["FastAPI"]
    Backend -->|role dns_backend<br/>reseau db_internal| DB
```

Le proxy DNS ne propose **pas d'API HTTP**. Les clients lui envoient des requetes DNS sur le port 53. Le backend ne transmet pas les actions d'administration au proxy : il lit et modifie PostgreSQL. Le proxy lit ces regles en base a chaque requete DNS.

### Reseaux Docker

- `dns-proxy` rejoint `dns_internal` pour joindre Unbound, et `db_internal` pour joindre PostgreSQL.
- PostgreSQL ne rejoint que `db_internal`, qui est un reseau Docker interne. Aucun port PostgreSQL n'est publie sur la VM.
- FastAPI rejoint `web_internal` et `db_internal`. Seul Nginx est publié sur TCP 80/443 pour le portail.
- Nginx rejoint `web_internal` pour joindre FastAPI et `web_ingress` pour publier ses ports sur l'hôte. Seul Nginx rejoint ce réseau non-interne ; il ne peut pas acceder directement a PostgreSQL.
- Sur `web_internal`, Nginx conserve l’adresse `172.30.0.2`; les adresses dynamiques sont allouées dans `172.30.0.16/28` afin de réserver cette IP.
- PostgreSQL n'a aucun port publié. Ne pas exposer FastAPI sur le port 8000.
- Le port DNS est lie a `127.0.0.1` par defaut. Pour tester depuis le LAN, regler `DNS_BIND_ADDRESS` sur l'IP privee de la VM et limiter l'acces au port 53 avec le pare-feu. Ne pas exposer un resolver ouvert sur Internet.

## 2. Parcours d'une requete DNS

1. Le client envoie une question DNS A, AAAA ou d'un autre type a `dns-proxy`.
2. Le proxy lit l'IP source et le nom demande.
3. Il cherche l'IP dans `clients`. Si elle n'est pas configuree, il choisit le groupe avec `is_default = TRUE`.
4. Il applique les listes actives associees au groupe :
   - en mode `blacklist`, une correspondance bloque le domaine, sauf exception;
   - en mode `whitelist`, seuls les domaines d'une liste blanche active correspondent comme autorises;
   - le domaine et ses domaines parents sont compares, donc une regle sur `example.org` s'applique aussi a `www.example.org`.
5. Il ajoute une ligne dans `query_logs`, avec la decision, le groupe, la liste correspondante et l'IP source.
6. S'il bloque, il repond `0.0.0.0` pour A, `::` pour AAAA et `NXDOMAIN` pour les autres types. Si PostgreSQL ne repond pas, il retourne `SERVFAIL` plutot que de laisser passer la requete sans filtrage.
7. S'il autorise, il transmet la requete a Unbound. Unbound repond depuis son cache, depuis la zone locale, ou depuis les DNS upstream.

Le proxy n'execute pas de resolution recursive lui-meme : Unbound s'en charge.

## 3. Schema relationnel

![Schema relationnel PostgreSQL](./database-schema.svg)

Le schéma DNS de [001](../database/migrations/001_initial_schema.sql) est complété par [002](../database/migrations/002_admin_auth.sql) pour les comptes et les sessions. Le service `db-migrate` consigne les versions dans `schema_migrations`. La base réside dans le volume `postgres_data`.

### Tables et relations

| Table | Role et colonnes importantes |
|---|---|
| `dns_groups` | Profils; `name`, `mode` (`blacklist`/`whitelist`), `is_default`. Une seule ligne peut etre le groupe par defaut. |
| `clients` | IP source `ip_address` de type `INET`, nom et `group_id`. Une IP ne peut etre associee qu'a un groupe. |
| `lists` | Nom, `list_type`, origine (`source_type`/`source_url`) et activation (`enabled`). |
| `domains` | Domaines d'une liste; unicite par `(list_id, domain)`. Stocker les domaines en minuscules sans point final. |
| `group_lists` | Table de liaison plusieurs-a-plusieurs entre groupes et listes. |
| `exceptions` | Domaines exemptes. `list_id IS NULL` designe une exception globale; sinon l'exception s'applique a une liste. |
| `query_logs` | Historique DNS : heure, IP source, domaine, type, decision, raison, groupe et liste correspondante. Les noms de groupe/liste sont aussi conserves comme instantanes. |
| `list_imports` | Historique des imports de fichiers : liste, fichier source, nombre de domaines et date. |

`query_logs.client_ip` est une valeur observee lors de la requete, pas une cle etrangere vers `clients`. Il faut donc s'attendre a voir l'IP telle qu'elle parvient au conteneur proxy (elle peut etre l'IP d'une passerelle/NAT).

### Donnees d'exemple initiales

- `Default` est en mode blacklist et contient `Blacklist Locale` (`doubleclick.net`, `ads.example.com`).
- `Mineurs` est en mode whitelist et contient `Whitelist Mineurs` (`example.org`, `lab.home.arpa`).
- Aucun client n'est automatiquement affecte a `Mineurs`. Tant que son IP n'est pas ajoutee a `clients`, il utilise `Default`.

### Migrations et persistance

Pour une base existante, suivre la [mise à jour vers 002](../database/README.md#mise-à-jour-vers-002) avant de relancer Compose. Le service `list-importer` dispose désormais du rôle `dns_importer`. Pour les évolutions suivantes, ajouter un fichier numéroté puis exécuter

```bash
docker compose run --rm db-migrate
```

Ne pas utiliser `docker compose down -v` pour conserver la base. Les migrations SQL sont executees avec le compte admin de migration; le proxy et le backend utilisent des comptes limites.

## 4. Connexion du backend a PostgreSQL

Pour le backend execute dans Docker, utiliser :

```yaml
environment:
  DB_HOST: database
  DB_PORT: "5432"
  DB_NAME: ${DB_NAME}
  DB_USER: dns_backend
  DB_PASSWORD: ${DB_BACKEND_PASSWORD}
networks:
  - web_internal
  - db_internal
```

Les secrets sont dans `.env`, qui ne doit pas etre commite. Ne pas publier `5432` dans `ports`, ne pas utiliser le compte admin dans l'API et ne pas connecter le navigateur directement a PostgreSQL.

Le role `dns_backend` peut gerer la configuration (groupes, clients, listes, domaines et exceptions), lire les journaux et ecrire l'historique des imports. Il ne peut pas modifier les journaux DNS ni administrer les roles PostgreSQL. Le role `dns_proxy` peut lire la configuration et inserer les journaux, mais pas modifier les regles.

### Exemples SQL pour le backend

Ces commandes montrent le schema, mais le backend doit utiliser des requetes parametrees (`$1`, `%s`, etc.), valider les donnees et utiliser des transactions pour les operations liees.

Creer un groupe :

```sql
INSERT INTO dns_groups (name, mode, is_default)
VALUES ('Invites', 'blacklist', FALSE)
RETURNING id;
```

Affecter un client au groupe `Mineurs` :

```sql
INSERT INTO clients (ip_address, name, group_id)
SELECT '192.0.2.50'::inet, 'poste-test', id
FROM dns_groups
WHERE name = 'Mineurs'
ON CONFLICT (ip_address)
DO UPDATE SET name = EXCLUDED.name, group_id = EXCLUDED.group_id,
              updated_at = CURRENT_TIMESTAMP;
```

Creer une blacklist, puis l'associer a `Default` :

```sql
BEGIN;
WITH new_list AS (
    INSERT INTO lists (name, list_type, source_type, enabled)
    VALUES ('Malware', 'blacklist', 'local', TRUE)
    RETURNING id
)
INSERT INTO group_lists (group_id, list_id)
SELECT dns_groups.id, new_list.id
FROM dns_groups CROSS JOIN new_list
WHERE dns_groups.name = 'Default';
COMMIT;
```

Ajouter un domaine a une liste existante :

```sql
INSERT INTO domains (list_id, domain)
SELECT id, 'malware.example'
FROM lists
WHERE name = 'Malware'
ON CONFLICT (list_id, domain) DO NOTHING;
```

Ajouter une exception propre a une liste :

```sql
INSERT INTO exceptions (list_id, domain)
SELECT id, 'safe.malware.example'
FROM lists
WHERE name = 'Malware'
ON CONFLICT DO NOTHING;
```

Une exception globale utilise `list_id = NULL` :

```sql
INSERT INTO exceptions (list_id, domain)
VALUES (NULL, 'safe.example')
ON CONFLICT DO NOTHING;
```

Changer le groupe par defaut doit se faire dans une transaction : mettre d'abord l'ancien `is_default` a `FALSE`, puis le nouveau a `TRUE`. L'index partiel garantit qu'il n'y a jamais deux groupes par defaut.

Consulter les requetes recentes :

```sql
SELECT timestamp, client_ip, domain, qtype, action, reason,
       group_name, matched_list_name
FROM query_logs
ORDER BY timestamp DESC
LIMIT 100;
```

Exemple de statistique journaliere :

```sql
SELECT date_trunc('day', timestamp) AS day, action, count(*) AS requests
FROM query_logs
GROUP BY day, action
ORDER BY day DESC, action;
```

Les exemples `192.0.2.x` et `*.example` sont des valeurs de documentation; utiliser les adresses et domaines de test adaptes a votre environnement.

## 5. Importer une blacklist ou une whitelist depuis un fichier

Les exemples sources sont `data/lists/blacklists/local.txt` et `data/lists/whitelists/minors.txt`. L'importeur accepte un domaine par ligne ou le format hosts (`0.0.0.0 ads.example`), ignore les lignes/commentaires `#`, normalise l'IDNA et refuse les domaines invalides ou les fichiers vides.

```bash
docker compose run --rm list-importer \
  --file /app/lists/blacklists/local.txt \
  --name "Blacklist Locale" --type blacklist --group Default

docker compose run --rm list-importer \
  --file /app/lists/whitelists/minors.txt \
  --name "Whitelist Mineurs" --type whitelist --group Mineurs
```

Chaque import **remplace le contenu de la liste choisie dans une transaction**; il ne fusionne pas silencieusement les lignes. Le changement est visible par le proxy aux requetes suivantes. L'importeur de fichiers locaux est implemente; le telechargement periodique de listes distantes n'est pas encore implemente.

Le backend peut egalement gerer directement les tables `lists`, `domains` et `group_lists`. Dans ce cas, la base est la source active des regles; les fichiers texte servent d'entrees d'import et ne se synchronisent pas automatiquement.

## 6. Zone DNS locale

`unbound/zones/lab.home.arpa.zone` est une zone de demonstration lue par l'`auth-zone` declaree dans `unbound/unbound.conf`. Elle contient des enregistrements SOA, NS, A, CNAME et MX. Unbound fournit par défaut une zone locale statique `home.arpa` qui peut renvoyer NXDOMAIN ; `local-zone: "lab.home.arpa." transparent` permet à l'`auth-zone` du sous-domaine de répondre tout en préservant le comportement du parent. `home.arpa` est un espace local; les IP `192.0.2.x` sont reservees aux exemples et ne sont pas routables.

La zone sert a associer des noms internes a des enregistrements DNS, comme un fichier hosts partage par le serveur DNS. Elle ne sert pas au blocage des domaines : le filtrage vient des tables PostgreSQL. Exemple : `www.lab.home.arpa` pointe vers `192.0.2.10`.

### Modifier la zone existante

1. Modifier le fichier sur l'hote `unbound/zones/lab.home.arpa.zone` (le montage est en lecture seule **dans** le conteneur).
2. Incrementer le numero de serial SOA.
3. Redemarrer Unbound pour relire le fichier :

```bash
docker compose restart unbound
docker compose logs --tail=50 unbound
dig @127.0.0.1 www.lab.home.arpa A
```

### Ajouter une nouvelle zone

Creer un fichier sous `unbound/zones/`, puis ajouter un bloc correspondant dans `unbound/unbound.conf` :

```conf
auth-zone:
    name: "test.home.arpa."
    zonefile: "/opt/unbound/etc/unbound/zones/test.home.arpa.zone"
    for-downstream: yes
```

Le repertoire `unbound/zones` est deja monte dans le conteneur. Redemarrer Unbound apres chaque changement de configuration ou de zone. Une zone publique necessite un domaine que vous controlez, des adresses IP reelles et une delegation DNS; la zone fournie est seulement locale.

**L'edition de zones depuis le frontend/backend n'est pas implementee.** Actuellement, les fichiers de zone sont de la configuration d'infrastructure modifiee manuellement. Pour proposer cette fonction plus tard, il faudra definir un workflow backend securise pour valider les enregistrements, generer la zone et faire recharger Unbound; ne pas donner au backend un acces arbitraire au systeme de fichiers ou au conteneur.

## 7. Tester le chemin DNS

Sur la VM, installer `dig` si necessaire (`sudo apt install dnsutils`). Pour le bind local par defaut :

```bash
dig @127.0.0.1 www.lab.home.arpa A
dig @127.0.0.1 doubleclick.net A +short
dig @127.0.0.1 doubleclick.net AAAA +short
dig +tcp @127.0.0.1 www.lab.home.arpa A
```

Attendu : `192.0.2.10` pour la zone locale, `0.0.0.0` pour le domaine bloque en A et `::` en AAAA. `example.org` est normalement transfere a Unbound/upstream pour le groupe `Default`.

Voir les journaux :

```bash
docker compose exec database sh -c \
  'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT client_ip, domain, qtype, action, reason, matched_list_name FROM query_logs ORDER BY id DESC LIMIT 20"'
```

Pour tester le groupe `Mineurs`, commencer par faire une requete puis relever l'IP inscrite dans `query_logs`. Affecter cette IP a `Mineurs` dans `clients`; ensuite `example.org` doit passer et les domaines hors whitelist doivent etre bloques. Attention : une IP ajoutee a un groupe change le filtrage de toutes les requetes qui arrivent avec cette IP.

## 8. Etat actuel et depannage

- Implemente : proxy DNS UDP/TCP, choix de groupe par IP, blacklist/whitelist, exceptions, journalisation, base PostgreSQL persistante, import de listes texte, zone locale de demonstration, API FastAPI, authentification administrateur, frontend Angular et reverse proxy Nginx.
- La liste des 30 opérations métier de l'interface et leur état de test est maintenue dans [API_COMPATIBILITY.md](../webapp/backend/docs/API_COMPATIBILITY.md). Les tests automatisés ne remplacent pas une recette sur la VM.
- Les fichiers de zone restent de la configuration d'infrastructure : leur édition depuis le portail n'est pas implémentée.
- La base conserve les donnees dans `postgres_data`; `docker compose down` ne supprime pas le volume. Ne pas utiliser `docker compose down -v`.
- Un ancien fichier SQLite `data/dnsfilter.db`, s'il existe, n'est pas importe automatiquement.

Si `db-migrate` echoue, consulter `docker compose logs db-migrate`. Une erreur SQL mentionnant litteralement `:'migration_name'` indique une ancienne version de `database/migrations/migrate.sh`; synchroniser la version corrigee, retirer uniquement le conteneur en echec (`docker compose rm -sf db-migrate`), puis relancer `docker compose up -d`. Ne pas supprimer le volume PostgreSQL.
