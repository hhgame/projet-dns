# Projet DNS Cyber

Le guide d'integration pour les equipes backend/frontend et le schema de la base sont dans [docs/dns-proxy-guide.md](docs/dns-proxy-guide.md).

## Déploiement et accès au site

Le Compose racine démarre PostgreSQL, ses migrations, le proxy DNS, Unbound, FastAPI et Nginx qui sert le frontend Angular. Seuls DNS et le site web sont publiés ; PostgreSQL et l'API ne sont pas exposés directement sur l'hôte. Sur une base existante, suivre d'abord la [procédure de migration](database/README.md#mise-à-jour-vers-002).

### Déploiement SSH sur la VM

Le script Windows `scripts/deploy-dns.ps1` importe/démarre la VM, récupère le dépôt, génère les secrets manquants et le certificat TLS pour l'adresse détectée, puis valide et lance Compose. Après le démarrage sain, il demande l'identifiant administrateur : s'il existe déjà, il le laisse intact ; sinon, il lance la CLI qui demande le mot de passe masqué deux fois et confirme la création. Il demande le mot de passe sudo dans la session SSH sans le stocker. Il conserve un `.env` existant et refuse d'en générer un nouveau s'il trouve déjà un volume PostgreSQL, afin d'éviter une perte d'accès aux données. Il demande aussi si le DNS doit être accessible depuis le PC hôte du réseau VMware de laboratoire ; répondre `o` pour l'activer, ou passer `-ExposeDnsToLan` pour forcer cette option.

Pour mettre à jour une VM déjà importée, ne passe pas `-OverwriteVm`. Cette option réimporte l'image de base : l'ancien dossier VM est sauvegardé sous `vm-backup-*`, mais les données de l'ancienne VM ne sont pas migrées vers la nouvelle.

```powershell
.\scripts\deploy-dns.ps1 `
  -DriveFileId "<ID_DU_FICHIER_GOOGLE_DRIVE>" `
  -RepoUrl "https://github.com/hhgame/projet-dns.git" `
  -ExposeDnsToLan
```

Sans l'option `-ExposeDnsToLan`, le portail Web est déployé mais le service DNS n'est pas accessible depuis Windows.

Sur Debian, se connecter en SSH et aller à la racine du dépôt :

```bash
ssh dev@192.168.199.128
cd /opt/projet-dns
```

Sur une nouvelle installation seulement, créer `.env` sans écraser un fichier existant :

```bash
test -f .env || cp .env.example .env
chmod 600 .env
```

Configurer ce fichier avec cinq mots de passe SQL non vides et distincts (`DB_PASSWORD`, `DB_PROXY_PASSWORD`, `DB_BACKEND_PASSWORD`, `DB_IMPORTER_PASSWORD` et `DB_ADMIN_CLI_PASSWORD`). Les valeurs d'exemple sont des placeholders, pas des secrets de déploiement. Garder `.env` privé, ne jamais le commiter. Définir `PUBLIC_HOST=192.168.199.128` pour la VM de test. Vérifier les changements locaux avant une mise à jour ; ne pas écraser de travaux non commités :

```bash
git status --short
git pull --ff-only
```

Pour un checkout ancien créé avec `sudo`, corriger une seule fois son propriétaire avant d'utiliser Git :

```bash
sudo chown -R "$USER":"$USER" /opt/projet-dns
chmod 600 .env
```

### Certificat local de démonstration

Créer le certificat auto-signé avec un SAN correspondant à l'adresse IP utilisée par le navigateur :

```bash
mkdir -p nginx/certs
openssl req -x509 -nodes -days 365 -newkey rsa:3072 \
  -keyout nginx/certs/privkey.pem \
  -out nginx/certs/fullchain.pem \
  -subj "/CN=192.168.199.128" \
  -addext "subjectAltName=IP:192.168.199.128"
chmod 600 nginx/certs/privkey.pem
sudo chown root:root nginx/certs/privkey.pem nginx/certs/fullchain.pem
```

Les certificats ne sont pas versionnés. Avec ce certificat de démonstration, le navigateur affichera un avertissement : l'accès est **https://192.168.199.128** (port 443 implicite). HTTP redirige vers HTTPS. Pour la production publique, utiliser un nom DNS et un certificat d'une autorité reconnue ; un certificat auto-signé n'est pas une configuration de production.

### Construire et vérifier les services

Après avoir récupéré une modification des adresses IP de `web_internal`, recréer les conteneurs et réseaux une fois avec `docker compose down`, puis `docker compose up -d --build`. Cette commande **sans `-v` préserve le volume PostgreSQL**. Pour les mises à jour ordinaires, le `git pull --ff-only` puis le `docker compose up -d --build` ci-dessous suffisent.

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps -a
docker compose logs --tail=80 db-migrate unbound dns-proxy backend nginx
```

`db-migrate` est un service ponctuel et doit apparaître `Exited (0)`. Les services persistants doivent être sains/en fonctionnement. Depuis la VM, contrôler HTTP API et DNS :

```bash
curl -k -i https://127.0.0.1/api/health/ready -H 'Host: 192.168.199.128'
curl -k -i https://127.0.0.1/api/public/stats -H 'Host: 192.168.199.128'
dig @127.0.0.1 www.lab.home.arpa A
dig @127.0.0.1 doubleclick.net A +short
```

Attendu : readiness `200`, `www.lab.home.arpa` résout vers `192.0.2.10`, et le domaine de test bloqué renvoie `0.0.0.0`. Le healthcheck Unbound vérifie aussi la zone locale. Pour utiliser le DNS depuis le LAN, définir `DNS_BIND_ADDRESS` à l'adresse privée de la VM. Filtrer le pare-feu : 80/443 pour les utilisateurs du portail et 53 UDP/TCP uniquement pour les clients DNS. **Ne pas publier/ouvrir 5432 (PostgreSQL) ou 8000 (FastAPI).**

Le script `deploy-dns.ps1` propose cette création à la fin du déploiement. Pour une installation manuelle, créer le compte avec la commande suivante :

```bash
docker compose -f docker-compose.yml -f webapp/backend/compose.dev.yml run --rm --build --no-deps admin-cli --username operateur
```

La commande demande le mot de passe interactivement. Les mises à jour utilisent `git pull --ff-only`, puis `docker compose up -d --build`. Le volume PostgreSQL est conservé ; ne pas utiliser `docker compose down -v`, qui le supprimerait.

### Activité personnelle

`GET /api/me/activity` est désactivée par défaut. Nginx définit les en-têtes IP à partir de `$remote_addr`; FastAPI ne les accepte qu'en provenance du conteneur Nginx exact `172.30.0.2`, avec valeurs cohérentes. Pour activer l'activité, configurer dans `.env` une adresse IP client exacte, stable et non partagée :

```dotenv
ACTIVITY_MODE=proxy
ACTIVITY_PROXY_IPS=172.30.0.2
ACTIVITY_DIRECT_IPS=192.168.199.50
```

Remplacer l'exemple par l'adresse source effective du poste autorisé puis recréer le backend. Ne pas autoriser une IP partagée par un routeur/NAT, car tous les appareils derrière celle-ci pourraient consulter le même historique. Voir [webapp/backend/README.md](webapp/backend/README.md#activité-personnelle).

### Tester le portail et le DNS depuis Firefox

Le frontend est servi par Nginx dans Docker : ouvrir `https://192.168.199.128`. Le certificat de laboratoire est auto-signé ; Firefox affichera un avertissement TLS. Pour ce test seulement, afficher les options avancées et accepter l'exception.

Pour tester le DNS depuis Windows, le déploiement doit avoir été lancé avec `-ExposeDnsToLan`. Cette option lie le port DNS à l'adresse IP de la VM au lieu de `127.0.0.1`. Vérifier d'abord depuis PowerShell :

```powershell
nslookup example.com 192.168.199.128
nslookup www.lab.home.arpa 192.168.199.128
nslookup doubleclick.net 192.168.199.128
```

Attendu : `example.com` résout normalement ; `www.lab.home.arpa` répond `192.0.2.10` (l'adresse de test de la zone, qui n'héberge pas le portail) ; `doubleclick.net` répond `0.0.0.0` car il est bloqué. Un nom inexistant, par exemple `inconnu.lab.home.arpa`, doit répondre `NXDOMAIN`. Pour ce dernier cas, l'échec est attendu.

Firefox utilise normalement le résolveur configuré dans Windows. Dans **Paramètres > Vie privée et sécurité > DNS via HTTPS**, désactiver DNS via HTTPS pour éviter qu'il contourne le résolveur système : ce projet fournit DNS classique UDP/TCP sur le port 53, pas un service DoH. Puis, dans les paramètres IPv4 de l'adaptateur réseau Windows utilisé pour les tests, configurer `192.168.199.128` comme serveur DNS et exécuter `ipconfig /flushdns`. Après les essais, remettre le DNS précédent ou réactiver l'obtention automatique.

Depuis PowerShell **lancé en administrateur**, trouver le nom exact de l'adaptateur utilisé, remplacer `Wi-Fi` ci-dessous par ce nom, puis configurer temporairement le résolveur :

```powershell
Get-NetAdapter | Format-Table -Auto Name, Status, InterfaceDescription
Set-DnsClientServerAddress -InterfaceAlias "Wi-Fi" -ServerAddresses 192.168.199.128
ipconfig /flushdns
```

Pour revenir à la configuration DNS automatique après les tests :

```powershell
Set-DnsClientServerAddress -InterfaceAlias "Wi-Fi" -ResetServerAddresses
ipconfig /flushdns
```

Dans Firefox, `https://example.com` doit fonctionner et `https://doubleclick.net` doit échouer à charger. La résolution de `www.lab.home.arpa` vers `192.0.2.10` est un test DNS uniquement : cette adresse est réservée à la documentation et le site ne doit pas s'ouvrir. Après un changement de résolveur, effacer le cache DNS de Firefox via `about:networking#dns`. Ne publie pas le port 53 sur Internet ; limite ce test au réseau VMware de laboratoire de confiance.

## Niveau de préparation à la production

La configuration décrite ici est adaptée à une démonstration ou à un réseau de laboratoire, mais **n’est pas certifiée prête pour une production exposée à Internet**. Avant toute mise en service réelle :

- Remplacer le certificat auto-signé par un certificat valide pour un nom DNS contrôlé et renouvelable automatiquement.
- Restreindre les ports entrants au strict nécessaire avec le pare-feu ; ne pas exposer un résolveur DNS ouvert.
- Remplacer les tags d’images mutables (`latest`, `stable-alpine`, tags de version sans digest) par des versions/digests approuvés et mettre en place une procédure de mise à jour et de retour arrière.
- Définir des sauvegardes chiffrées hors VM de PostgreSQL, tester une restauration et documenter la conservation des journaux DNS.
- Générer, protéger et renouveler les secrets de `.env`; ne jamais utiliser les placeholders de `.env.example`.
- Exécuter les tests automatisés, scanner les images/dépendances et effectuer une recette de bout en bout sur la VM derrière HTTPS. Le build Angular seul ne valide pas Docker, Nginx, TLS, le pare-feu ou les réponses DNS.

L’accès `/api/me/activity` reste désactivé par défaut ; son ouverture exige une IP client stable, exclusive et non partagée. Les journaux DNS contiennent des données de navigation et nécessitent une politique de confidentialité et de rétention.

## Architecture et acces reseau

- Les clients DNS accedent au proxy sur le port 53 UDP/TCP.
- Le proxy consulte PostgreSQL pour les groupes, listes et exceptions, puis journalise les requetes.
- Les requetes autorisees sont transmises a Unbound, qui fournit le cache et le transfert DNS.
- PostgreSQL n'a aucun port publie sur l'hote. Il est joignable seulement sur le reseau Docker interne `db_internal`.
- FastAPI rejoint `web_internal` et `db_internal`. Nginx rejoint `web_internal` pour joindre FastAPI et `web_ingress` pour publier le portail sur l'hôte ; il ne rejoint pas `db_internal`. Son IP fixe `172.30.0.2` sur `web_internal` est réservée hors de la plage dynamique `172.30.0.16/28` pour éviter que FastAPI ne reçoive cette même adresse. Seul Nginx est connecté au réseau non-interne `web_ingress`.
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

`unbound/zones/lab.home.arpa.zone` est une vraie zone de demonstration chargee par `unbound/unbound.conf`. Unbound réserve `home.arpa` avec une zone locale NXDOMAIN par défaut ; `local-zone: "lab.home.arpa." transparent` laisse l'`auth-zone` autoritaire répondre pour ce sous-domaine sans désactiver la protection du parent. `home.arpa` est reserve a l'usage local; les IP `192.0.2.x` sont reservees a la documentation et ne sont pas des adresses de production. Cette zone ne represente pas un domaine public appartenant au groupe.

Les fichiers de zone DNS definissent des enregistrements (SOA, NS, A, CNAME, MX). Ils ne definissent pas les blacklists ou whitelists, qui sont stockees dans PostgreSQL.

Pour tester le chemin complet via le proxy :

```bash
dig @127.0.0.1 www.lab.home.arpa A
dig @127.0.0.1 doubleclick.net A +short
dig +tcp @127.0.0.1 www.lab.home.arpa A
```

La zone locale repond `192.0.2.10`; le domaine de test bloque repond `0.0.0.0`. Les requetes sont journalisees dans `query_logs`.
