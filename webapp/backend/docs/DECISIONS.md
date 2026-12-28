# Vigie DNS — Décisions techniques

Le [backend FastAPI](../README.md) fournit la connexion et la déconnexion des administrateurs, les statistiques publiques, le tableau de bord, les journaux, la gestion des listes et de leurs domaines et deux sondes techniques. La [matrice API](API_COMPATIBILITY.md) distingue les tests backend de l’intégration Angular. Les choix ci-dessous couvrent aussi les phases futures.

## Décisions retenues côté backend

| Choix | Justification |
|---|---|
| Python 3.12 et Docker | Aligner la version Python sur le proxy et reproduire l’environnement sans installation Python sur Windows. |
| Monolithe modulaire | Partager le code entre le serveur FastAPI et la CLI ponctuelle tout en séparant leurs processus et leurs droits SQL. |
| FastAPI, Pydantic, OpenAPI et préfixe `/api` | Décrire les entrées et sorties, limiter les champs exposés selon le public et comparer l’interface générée au contrat Angular. |
| PostgreSQL existant, Psycopg 3 synchrone avec pool | Partager la source de vérité avec le proxy, borner les connexions et garder les transactions explicites. |
| SQL paramétré | Séparer les données des instructions SQL. Choisir les colonnes et sens de tri dans une liste autorisée. |
| Argon2id | Protéger les mots de passe avec un hachage dédié dont le coût mémoire et le temps de calcul doivent rester compatibles avec les ressources disponibles. |
| Sessions révocables avec expiration et jeton Bearer opaque | Angular transmet le jeton sans le décoder. Le serveur vérifie à chaque appel protégé la validité de la session et les droits du compte. |
| Pytest | Automatiser les scénarios métier et les refus d’accès. Tester sur PostgreSQL isolé les contraintes, les droits et les transactions. |
| V1 sans renouvellement ni téléchargement distant | Couvrir les appels existants et limiter les mécanismes de session et les accès réseau sortants. Une URL distante indique la provenance. |

## Disponibilité du socle

Le pool démarre sans connexion initiale. Docker vérifie le processus avec `/api/health/live`, qui reste accessible pendant une panne SQL. La sonde `/api/health/ready` exécute `SELECT 1` et signale une indisponibilité par HTTP 503. Cette séparation permet de distinguer une panne de l’API d’une difficulté d’accès à la base sans exposer de diagnostic interne.

## Statistiques publiques — Conventions appliquées à confirmer avec Yasmine

- Une instruction SQL renvoie une seule ligne et garantit un instantané cohérent. Les journaux sont comptés sur `[T − 24 h, T[`, où `T` est le début de la transaction PostgreSQL. Les comparaisons entre instants `TIMESTAMPTZ` couvrent 24 heures écoulées indépendamment du fuseau d’affichage.
- Les décisions `ALLOWED` et `BLOCKED` précèdent la résolution par Unbound. Un échec de résolution ultérieur ne change pas la décision. Le backend rejette tout total incohérent et tout compteur hors des entiers sûrs de JavaScript.
- Le taux vaut `100 × blocked / total`, arrondi au centième supérieur en cas d’égalité. Sans trafic, la route renvoie HTTP 200 sans `block_rate`. Angular recalcule la proportion à partir des volumes.
- La configuration est celle de l’instantané, sans restriction temporelle. Toutes les listes activées comptent, même vides ou sans groupe, listes blanches et noires confondues. Un domaine présent dans plusieurs listes activées compte une fois. Les exceptions ne sont pas soustraites.
- Le modèle de réponse limite les données aux agrégats. Des variations de faible volume peuvent rester déductibles sur un petit réseau. La fréquence de publication reste à discuter si le portail devient accessible au-delà du laboratoire.

## Lectures administratives — Phases 4A et 4B

Chaque lecteur exécute une seule instruction PostgreSQL. Les différents calculs d’une réponse partagent ainsi le même instantané. Le routeur `/api/admin` vérifie la session et le rôle avant d’emprunter une connexion pour la lecture. Il désactive la mise en cache et masque les valeurs des filtres dans les réponses de validation. Les modèles public et administratif partagent le contrôle des volumes et du taux, sans inclure de champ individuel dans le modèle public.

- **Tableau de bord** — Même fenêtre glissante de 24 heures que la vue publique. `date_bin` aligne les heures sur le début de la fenêtre et `generate_series` complète les heures sans trafic. Les compteurs de configuration correspondent aux clients enregistrés, à tous les groupes et aux listes activées. Les classements portent sur les journaux, y compris les IP sans fiche client.
- **Journaux** — Les filtres se cumulent. `strpos` sur du texte en minuscules traite `%` et `_` littéralement. `host(client_ip)` retire le masque. Les noms historiques proviennent de `query_logs`. L’intervalle UTC est fermé à gauche et ouvert à droite. Sans bornes, la lecture couvre tout l’historique disponible.
- **Pagination** — Le comptage filtré est indépendant du découpage. Une page hors limites conserve le total. Le tri associe `timestamp` et `id` dans le même sens. Entre deux appels, les insertions ou purges peuvent décaler une page. Angular redemande la première si la page disparaît.
- **À confirmer avec Yasmine** — Toujours 24 tranches, même à trafic nul. Cinq résultats au maximum par tableau. À égalité de volume, départager par domaine croissant ou par adresse en ordre PostgreSQL `INET`. Pour les journaux, exiger `limit=10`, `offset` non négatif et `order` explicite comme dans le service Angular.
- **Performance** — Mesurer sur un volume représentatif avant toute évolution. Étudier un index `(timestamp DESC, id DESC)`, puis éventuellement `(action, timestamp DESC, id DESC)`. Les recherches de fragments, les classements, le total exact et les grands décalages peuvent rester coûteux. Un index trigramme nécessiterait de réécrire la recherche avec des motifs littéraux échappés et de valider son intérêt. Aucun index ajouté.

## Gestion des listes

- **Catalogue** — Une jointure externe avec agrégation inclut les listes sans domaine. Le nom est nettoyé aux extrémités, puis PostgreSQL garantit son unicité en distinguant la casse. Les URL restent des métadonnées. L’API limite les nouveaux noms et les renommages à 255 points de code après normalisation. La limite ne s’applique pas aux noms historiques conservés.
- **Doublons** — Les créations ciblent `(name)` ou `(list_id, domain)` avec [ON CONFLICT DO NOTHING](https://www.postgresql.org/docs/17/sql-insert.html). L’absence d’insertion donne `409` sans diagnostic d’unicité pour ces conflits. Un renommage concurrent ou en doublon peut encore inscrire le nom dans les traces PostgreSQL. Restreindre leur accès, car la journalisation détaillée peut aussi enregistrer les paramètres SQL.
- **Écritures** — Chaque transaction utilise les droits existants de `dns_backend`. Le PATCH verrouille la liste avant de fusionner les champs présents et de valider la provenance. Deux modifications partielles de champs distincts se conservent. Pour un même champ, la dernière écriture validée prévaut. Le contrat ne fournit pas de version du formulaire.
- **Type** — Refuser un changement incompatible avec le mode d’un groupe associé ou qui laisserait des exceptions ciblées sur une whitelist. La suppression s’appuie sur les clés étrangères de 001.
- **Dernière whitelist** — Le proxy bloque tout sans correspondance en mode whitelist. Par précaution, la désactivation ou la suppression qui ferait perdre la dernière whitelist active et non vide d’un groupe par défaut ou affecté à un client reçoit `409`. Les groupes sont verrouillés par ID avant de vérifier les autres listes. Pour un retrait individuel, vérifier d’abord que le domaine appartient à la liste verrouillée. Si c’est son dernier domaine, exécuter la protection avant le retrait, pendant que la liste est encore non vide.
- **Verrous** — Après le verrou de liste, [FOR NO KEY UPDATE](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS) sérialise les retraits par groupe tout en permettant la vérification de la clé étrangère des journaux. Pour les groupes qui perdraient leur dernière whitelist, `FOR UPDATE` bloque aussi les nouvelles affectations pendant le contrôle. Une requête distincte relit les clients après l’attente.
- **Journalisation DNS** — Le journal peut encore attendre sur la liste modifiée elle-même. Si une liste disparaît entre les transactions de `evaluate_query` et `log_query`, son identifiant devient invalide. `ON DELETE SET NULL` protège uniquement les lignes déjà inscrites. Le proxy traite cette erreur par `SERVFAIL`. Étudier avec Hugo la conservation du nom historique avec une référence nulle en cas de disparition.
- **Domaines** — Après retrait des espaces externes et des points finaux, appliquer le codec Python `idna` puis les minuscules ASCII comme [l’importeur](../../../dns-proxy/import_lists.py). Limites de 63 caractères par label et 253 au total après conversion. L’unicité vaut par liste. Le filtre `q` cible le nom ASCII stocké, sans convertir les fragments Unicode en IDNA. Le total et la page partagent un instantané SQL.
- **Concurrence avec l’importeur** — Le programme externe lit le type avant son écriture et peut réactiver une liste. Éviter les modifications simultanées d’une même liste depuis les deux outils jusqu’à la coordination prévue en phase 7.

## Aperçu des imports

- **Réception** — Le [parseur multipart](https://multipart.readthedocs.io/en/latest/api.html) traite les octets en mémoire après autorisation. L’API compte les octets reçus même sans `Content-Length`, limite le fichier à 1 Mio et le corps à 1 Mio + 16 Kio pour l’enveloppe. Délai de réception de 30 secondes, à coordonner avec Nginx et le délai Angular de 60 secondes.
- **Ressources** — Sur une cible de 2 vCPU et 3,8 Gio partagée avec PostgreSQL et le DNS, 1 Mio permet déjà des dizaines de milliers de noms ordinaires. Le décodage, la déduplication et le tri nécessitent davantage de mémoire que le fichier. Deux aperçus simultanés par processus, du début de la réception à la fin de l’analyse, puis refus immédiat en `503` au-delà. Réévaluer ces limites avant de multiplier les processus.
- **Lecture seule** — Une transaction SQL en lecture seule vérifie la liste et lit les groupes compatibles, y compris ceux qui ne lui sont pas associés. La connexion est libérée avant le traitement IDNA hors de la boucle HTTP. L’analyse reprend la normalisation du proxy et continue après chaque nom invalide. Aucun fichier persistant ni historique, aucune réservation de la liste.

## Propositions à valider

- **Activité** — Limiter l’historique aux 100 dernières lignes sur la période autorisée. Refuser avec `403` si la source ne peut être isolée.
- **Filtrage** — Préserver exactement un groupe par défaut lors de la future gestion des groupes.
- **Imports** — Revalider le fichier à la confirmation, remplacer les domaines en une transaction et inscrire l’administrateur authentifié dans l’historique. Les deux envois prévus par Angular ne prouvent pas que la liste est restée inchangée entre eux.

## Authentification — Choix retenus côté backend

La [migration 002](../../../database/migrations/002_admin_auth.sql) isole les comptes et sessions dans le schéma `auth`. FastAPI conserve `dns_backend`. L’importeur utilise `dns_importer` pour éviter tout accès aux comptes. La [commande de création](../README.md#créer-un-administrateur) utilise `dns_admin_cli`. La [procédure de mise à jour](../../../database/README.md#mise-à-jour-vers-002) inclut la rotation du secret auparavant partagé.

- **Création** — Une connexion Psycopg ponctuelle suffit pour une seule transaction. Le rôle peut uniquement insérer l’identifiant et l’empreinte. La contrainte d’unicité arbitre aussi les créations concurrentes. Aucune lecture préalable ni récupération d’identifiant n’est nécessaire.
- **Mot de passe** — [argon2-cffi](https://argon2-cffi.readthedocs.io/en/stable/api.html) génère le sel de chaque empreinte Argon2id. Paramètres initiaux de 19 Mio, deux itérations et un degré de parallélisme de 1. La mesure unitaire sur VM reste à compléter par un test de charge. La saisie est conservée à l’identique, avec un minimum de 15 points de code à la création et le plafond de 128 unités UTF-16 du formulaire Angular.

### Sessions internes

- **Stockage** — Chaque création génère un jeton opaque avec `secrets.token_urlsafe(32)`. PostgreSQL reçoit uniquement son empreinte SHA-256 en `BYTEA`. Le jeton est remis au code appelant sous forme de `SecretStr` après validation de la [transaction du pool Psycopg](https://www.psycopg.org/psycopg3/docs/api/pool.html). Une collision ne remplace jamais une session existante.
- **Validité** — Chaque opération ouvre une transaction courte. Le `CURRENT_TIMESTAMP` de PostgreSQL fixe la création et l’échéance à 900 secondes. La lecture exige une expiration strictement future, une session non révoquée et un compte actif. Elle ne prolonge rien. L’identité retournée contient uniquement l’ID, le nom du compte et le rôle `ADMIN`.
- **Révocation** — Un seul `UPDATE` cible l’empreinte et vérifie à nouveau toutes les conditions de validité. En concurrence, PostgreSQL [réévalue la condition](https://www.postgresql.org/docs/17/transaction-iso.html) après la première écriture. Une seule révocation réussit. Les autres sessions du compte restent indépendantes.
- **Résultats** — Une session invalide donne `None` à la vérification et `False` à la révocation. Une indisponibilité lève `SessionUnavailable`. Les autres échecs SQL lèvent `SessionStoreError` sans transmettre les diagnostics bruts.

La désactivation d’un compte bloque ses sessions tant qu’il reste inactif. Pour éviter qu’une réactivation ultérieure rétablisse les sessions encore valides, la future procédure de désactivation devra aussi les révoquer dans la même transaction.

### Connexion HTTP

- **Authentification** — La première transaction lit le compte actif puis rend la connexion au pool avant le calcul Argon2id. Pour un compte absent ou désactivé, le service vérifie une empreinte factice préparée au démarrage. Le refus reste identique. L’insertion de la session exige toujours le même ID, le même nom, la même empreinte et un compte actif. Le jeton est extrait de `SecretStr` uniquement pour construire la réponse de succès après validation de la transaction.
- **Erreurs Argon2id** — Seul `VerifyMismatchError` indique un mot de passe incorrect. Une empreinte stockée inutilisable ou une panne de vérification donne une erreur générique `500` sans session. Les identifiants refusés conservent le même `401`.
- **Limitation** — Un verrou protège le décompte des cinq tentatives sur 60 secondes glissantes, succès compris. Une horloge monotone évite les effets des corrections de l’heure système. À 1 024 identifiants actifs, tout nouvel identifiant reçoit `429` jusqu’à libération d’une place. Aucun compteur actif n’est évincé. Un sémaphore limite à deux les vérifications simultanées.
- **Limites** — Un tiers peut consommer le quota d’un compte ou saturer les compteurs. Chaque processus Uvicorn détient ses propres limites, perdues au redémarrage. Conserver un seul processus pour ce déploiement et coordonner avec Nginx une limitation complémentaire par source avant exposition réseau.

### Déconnexion et autorisations

- **Déconnexion** — Le [Bearer FastAPI](https://fastapi.tiangolo.com/reference/security/#fastapi.security.HTTPBearer) est extrait sans lecture SQL. La révocation conditionnelle valide déjà le compte et la session. Un seul appel concurrent peut obtenir `204`. Par convention, un jeton expiré ou déjà révoqué donne `401` avec le même défi Bearer qu’un jeton invalide. Le filtrage des erreurs de corps JSON par `LoginRoute` reste limité à la connexion.
- **Routes administratives** — Le routeur commun impose `Depends(require_admin)`. Sa dépendance `get_current_admin` vérifie la session en base et retourne l’identité interne. Le contrôle du rôle exact `ADMIN` réutilise cette identité sans nouvelle requête. Une session invalide entraîne `401`, un rôle insuffisant `403`. Aucun traitement métier ne doit précéder ces contrôles.

## Décisions à coordonner

- **Hugo** — Revoir la migration, les privilèges et la rotation des secrets avant intégration. Définir la purge des sessions expirées. Confirmer les règles de groupe, les cas IDNA, les IP réellement journalisées et la conservation des données.
- **Yasmine** — Le contrat `ebadb30` reprend les cinq champs de connexion et les 900 secondes. Valider ensemble le `401` après expiration ou révocation, les agrégats, la pagination et les conflits d’import. Décider si une version de liste ou une preuve d’aperçu doit compléter le contrat.
- **Responsable Nginx à confirmer** — Valider HTTPS sur origine commune, conservation du préfixe `/api`, limitation des tentatives, taille des envois et délais compatibles avec Angular (10 secondes par appel, 60 par envoi multipart).
- **Nginx et Hugo** — Définir les mandataires de confiance et vérifier la concordance des IP HTTP et DNS sur deux postes. Documenter NAT, réattribution d’adresses et prise en charge IPv4 et IPv6 avant toute ouverture de l’activité personnelle.
