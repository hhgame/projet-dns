# Projet DNS Cyber

Le guide d'integration pour les equipes backend/frontend et le schema de la base sont dans [docs/dns-proxy-guide.md](docs/dns-proxy-guide.md).

## Demarrage

**Installation existante** — Suivre la [mise à jour vers 002](database/README.md#mise-à-jour-vers-002) avant de relancer Compose.

**Installation neuve**

1. Copier `.env.example` vers `.env`.
2. Renseigner cinq mots de passe SQL distincts pour la base, le proxy, le backend, l'importeur et la future CLI. Générer chaque valeur séparément, par exemple avec `openssl rand -hex 32`.
3. Demarrer la stack avec `docker compose up --build -d`.

Le service `db-migrate` applique les migrations SQL et cree les roles applicatifs avant le demarrage du proxy. Un etat `Exited (0)` pour ce service ponctuel est normal.

## Acceder au frontend depuis Windows

Le Compose principal demarre la pile DNS et PostgreSQL, mais ne demarre pas encore Angular, FastAPI en production ou Nginx. Pour tester l'interface en mode integration, le frontend tourne sur le PC Windows et un tunnel SSH securise transmet ses appels API au backend de la VM. Le backend FastAPI doit deja tourner sur la VM.

### Preparer le backend sur la VM

Depuis la racine du depot sur Debian, verifier que PostgreSQL est demarre et que les migrations ont reussi :

```bash
cd /opt/projet-dns
docker compose ps -a
docker compose run --rm db-migrate
```

Le fichier `.env` doit contenir cinq mots de passe SQL renseignes et distincts. Ne pas continuer si `db-migrate` echoue. Demarrer ensuite FastAPI avec le Compose de developpement :

```bash
docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml config --quiet
docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml up --build -d --no-deps backend
curl -i http://127.0.0.1:8000/api/health/ready
```

La sonde `ready` doit repondre `200`. Si aucun compte administrateur n'a encore ete cree, en creer un interactivement :

```bash
docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml run --rm --build --no-deps admin-cli --username operateur
```

Choisir un nom d'utilisateur a la place de `operateur`, puis saisir le mot de passe demande par la CLI. Le backend de developpement ecoute sur `127.0.0.1:8000` de la VM ; ne pas publier ce port sur le reseau.

### Lancer le tunnel et Angular sur Windows

Pre-requis : Windows OpenSSH (`ssh.exe`), Node.js/npm et un acces SSH a la VM. Depuis PowerShell, a la racine du depot :

```powershell
.\scripts\start-frontend.ps1
```

Le script utilise par defaut `dev@192.168.199.128`, ouvre un tunnel entre `127.0.0.1:18000` sur le PC et `127.0.0.1:8000` sur la VM, attend que l'API reponde `ready`, puis lance Angular avec la configuration `integration`. Il demande le mot de passe SSH si necessaire. Si `webapp/frontend/node_modules` n'existe pas, le script execute d'abord `npm ci`.

Ouvrir **http://localhost:4200** dans le navigateur du PC qui execute le script. Garder la fenetre PowerShell ouverte pendant le test ; `Ctrl+C` arrete Angular et ferme le tunnel cree par le script. Pour une autre adresse ou un autre compte SSH, passer les parametres :

```powershell
.\scripts\start-frontend.ps1 -VmHost 192.168.199.128 -SshUser dev
```

Le script ne demarre pas Docker ni FastAPI sur la VM ; cette preparation est a faire une fois avant le test. Il ne modifie pas `proxy.integration.json` : il cree une configuration proxy temporaire adaptee au port local `18000`.

### Parcours de test et limites actuelles

- Tester la connexion, `/stats`, `/admin/dashboard`, `/admin/logs` et la lecture/modification des listes et domaines avec l'API reelle.
- L'aperçu d'import est disponible, mais sa confirmation cote API ne l'est pas encore.
- `/me`, `/admin/exceptions`, `/admin/groups` et `/admin/clients` appellent des routes FastAPI encore absentes ; ces ecrans ne sont donc pas raccordes en mode integration.
- Le mode `demo` utilise des donnees simulees et ne teste pas le backend.

Voir le detail des correspondances et des routes manquantes dans [connexion API-FRONT.md](./connexion%20API-FRONT.md) et les commandes backend dans [webapp/backend/README.md](./webapp/backend/README.md).

## Architecture et acces reseau

- Les clients DNS accedent au proxy sur le port 53 UDP/TCP.
- Le proxy consulte PostgreSQL pour les groupes, listes et exceptions, puis journalise les requetes.
- Les requetes autorisees sont transmises a Unbound, qui fournit le cache et le transfert DNS.
- PostgreSQL n'a aucun port publie sur l'hote. Il est joignable seulement sur le reseau Docker interne `db_internal`.
- Le futur backend doit rejoindre `web_internal` et `db_internal`. Nginx doit rejoindre uniquement `web_internal`, pas `db_internal`.
- Par defaut, le port DNS est publie uniquement sur `127.0.0.1`. Pour les clients du LAN, definir `DNS_BIND_ADDRESS` a l'adresse privee de la VM et filtrer le port 53 avec le pare-feu. Ne pas exposer ce resolver sur Internet.

Exemple de configuration pour le futur service backend :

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

Le role `dns_backend` peut gerer les groupes, clients, listes, domaines et exceptions, et lire les journaux. Le role `dns_proxy` a uniquement les droits necessaires pour lire la configuration et ajouter des journaux. N'utilisez pas le compte admin PostgreSQL dans le backend.

## Schema PostgreSQL

Le schema versionne est dans `database/migrations/`. La table `schema_migrations` garde trace des versions appliquees. Le contrat detaillant les tables et privileges est dans [`database/README.md`](./database/README.md). Le volume Docker nomme `postgres_data` conserve les donnees au redemarrage et apres `docker compose down`; ne pas utiliser `docker compose down -v` si elles doivent etre gardees.

Les anciennes tables PostgreSQL reconnues sont mises a niveau par migration. Un ancien fichier SQLite `data/dnsfilter.db`, s'il existe, n'est pas importe automatiquement.

Tables principales :

- `dns_groups` : profils de filtrage (`blacklist` ou `whitelist`), dont le groupe par defaut.
- `clients` : association d'une adresse IP source a un groupe.
- `lists` et `domains` : listes et domaines contenus.
- `group_lists` : listes actives pour chaque groupe.
- `exceptions` : exceptions a une blacklist, par liste ou globales.
- `query_logs` : IP source, domaine, type DNS, decision, groupe et liste correspondante.
- `list_imports` : historique des imports.

Pour ajouter une migration, creer un nouveau fichier numerote dans `database/migrations/`, puis lancer `docker compose run --rm db-migrate`. Les migrations deja enregistrees ne sont pas rejouees.

## Import de listes

Les exemples se trouvent dans `data/lists/blacklists/local.txt` et `data/lists/whitelists/minors.txt`. Les fichiers acceptent un domaine par ligne ou le format hosts (`0.0.0.0 domaine`). Les commentaires commencant par `#` sont ignores.

Importer ou remplacer la blacklist locale :

```bash
docker compose run --rm list-importer \
  --file /app/lists/blacklists/local.txt \
  --name "Blacklist Locale" --type blacklist --group Default
```

Importer ou remplacer la whitelist du groupe Mineurs :

```bash
docker compose run --rm list-importer \
  --file /app/lists/whitelists/minors.txt \
  --name "Whitelist Mineurs" --type whitelist --group Mineurs
```

Un import remplace les domaines de la liste choisie dans une transaction. Il refuse les fichiers vides, les noms de domaine invalides et les groupes dont le mode ne correspond pas au type de liste.

## Zone DNS locale

`unbound/zones/lab.home.arpa.zone` est une vraie zone de demonstration chargee par `unbound/unbound.conf`. `home.arpa` est reserve a l'usage local; les IP `192.0.2.x` sont reservees a la documentation et ne sont pas des adresses de production. Cette zone ne represente pas un domaine public appartenant au groupe.

Les fichiers de zone DNS definissent des enregistrements (SOA, NS, A, CNAME, MX). Ils ne definissent pas les blacklists ou whitelists, qui sont stockees dans PostgreSQL.

Pour tester le chemin complet via le proxy :

```bash
dig @127.0.0.1 www.lab.home.arpa A
dig @127.0.0.1 doubleclick.net A +short
dig +tcp @127.0.0.1 www.lab.home.arpa A
```

La zone locale repond `192.0.2.10`; le domaine de test bloque repond `0.0.0.0`. Les requetes sont journalisees dans `query_logs`.
