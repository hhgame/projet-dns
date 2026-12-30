# Vigie DNS — Décisions techniques

Le [backend FastAPI](../README.md) fournit la connexion et la déconnexion des administrateurs, les statistiques publiques, le tableau de bord, les journaux, la gestion des listes, domaines, exceptions, groupes et clients IP ainsi que deux sondes techniques. La [matrice API](API_COMPATIBILITY.md) distingue les tests backend de l’intégration Angular. Les choix ci-dessous couvrent aussi les phases futures.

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
- **Retraits de whitelist** — Après le verrou de liste, acquérir les groupes par ID avec [`FOR NO KEY UPDATE`](https://www.postgresql.org/docs/17/explicit-locking.html#LOCKING-ROWS) puis renforcer en `FOR UPDATE` les groupes sans alternative avant de relire leurs clients. Les deux acquisitions dans `protect_last_whitelist` utilisent [`NOWAIT`](https://www.postgresql.org/docs/17/sql-select.html#SQL-FOR-UPDATE-SHARE). Un renommage peut détenir le groupe en attendant une référence de journal DNS, alors que le journal attend notre liste. Attendre le premier verrou fermerait déjà le cycle. L’API annule donc le retrait avec `409` en cas de contention. Les vérifications de dernière liste et de première affectation restent obligatoires.
- **Journalisation DNS** — Un journal peut toujours attendre une écriture en cours. Voir les [limites du proxy](#coordination-avec-le-proxy-dns).
- **Domaines** — Après retrait des espaces externes et des points finaux, appliquer le codec Python `idna` puis les minuscules ASCII comme [l’importeur](../../../dns-proxy/import_lists.py). Avant IDNA, limiter à 128 points de code par label et 512 par domaine, environ deux fois les limites de sortie (63 et 253 caractères ASCII). Cette marge permet les compositions Unicode tout en bornant le travail parfois quadratique de Punycode. L’importeur externe peut accepter des entrées plus longues qui se réduisent après conversion, par exemple un nom allongé par des traits d’union conditionnels. L’unicité vaut par liste. Le filtre `q` cible le nom ASCII stocké, sans convertir les fragments Unicode en IDNA. Le total et la page partagent un instantané SQL.
- **Importeur externe** — Exclure les imports externes simultanés avec l’administration. L’importeur lit le mode du groupe avant de verrouiller la liste. Une modification entre les deux peut laisser une blacklist liée à un groupe whitelist. Les clés étrangères ne contrôlent pas les types. Le proxy ignore ce lien et Angular refuse le chargement. Coordonner avec Hugo la revalidation dans l’ordre liste puis groupe, sous les droits restreints de `dns_importer`. L’import HTTP utilise déjà cet ordre.

## Imports de domaines

- **Réception** — Le [parseur multipart](https://multipart.readthedocs.io/en/latest/api.html) traite les octets en mémoire après autorisation. L’API compte les octets reçus même sans `Content-Length`, limite le fichier à 1 Mio et le corps à 1 Mio + 16 Kio pour l’enveloppe. Délai de réception de 30 secondes, à coordonner avec Nginx et le délai Angular de 60 secondes.
- **Multipart** — Vérifier les noms des paramètres sur les en-têtes originaux, car le dictionnaire du parseur masque les doublons. Les valeurs citées peuvent contenir un point-virgule. Valider le nom de fichier dès l’aperçu avec la même règle qu’à la confirmation. Le parseur conserve ses exceptions. Détacher leurs traces et les exceptions liées avant de produire un refus générique évite de retenir le formulaire jusqu’à la collecte cyclique.
- **Ressources** — Sur une cible de 2 vCPU et 3,8 Gio partagée avec PostgreSQL et le DNS, 1 Mio permet déjà des dizaines de milliers de noms ordinaires. Le décodage, la déduplication et le tri nécessitent davantage de mémoire que le fichier. Aperçus et confirmations se partagent deux places par processus, de la réception à la fin du traitement. Une troisième demande reçoit `503`. Réévaluer ces limites avant de multiplier les processus.
- **Aperçu** — Une transaction SQL en lecture seule vérifie la liste et lit les groupes compatibles, y compris ceux qui ne lui sont pas associés. La connexion est libérée avant le traitement IDNA hors de la boucle HTTP. L’analyse reprend la normalisation du proxy et continue après chaque nom invalide. Aucun fichier persistant ni historique, aucune réservation de la liste.

Le délai de réception exclut l’analyse et la transaction. L’acquisition d’une connexion est limitée à 3 s et chaque instruction PostgreSQL à 2 s, attente de verrou comprise. Plusieurs lots peuvent donc dépasser ensemble les 60 s du client Angular. Une attente SQL excessive peut produire `503`. Aucune garantie de délai global. Vérifier aussi la taille du corps multipart complet et les délais chez Nginx.

### Confirmation

- **Intégrité** — Réanalyser les octets reçus avant d’ouvrir la transaction d’écriture. Refuser toute erreur et tout ensemble vide. Verrouiller la liste par ID (`FOR NO KEY UPDATE`), puis le groupe choisi (`FOR SHARE`) et vérifier leurs types sous verrou. Les écritures 6A et 6B sur cette liste attendent. Une clé étrangère de journal DNS peut toujours référencer la liste pendant le remplacement.
- **Atomicité** — Supprimer uniquement les domaines de cette liste et insérer les noms uniques par tableaux paramétrés de 10 000 au plus avec `unnest`. Les lots limitent le travail par instruction sans fractionner la transaction. Conserver les associations et ajouter le couple groupe/liste avec `ON CONFLICT DO NOTHING`. Une dernière whitelist utilisable reste non vide et active avant et après validation. Les autres connexions ne voient jamais l’étape intermédiaire vide.
- **Historique** — Garder seulement le nom final du fichier, sans chemin Windows ou Unix. Comme l’importeur, laisser `performed_by` prendre la valeur SQL `CURRENT_USER`, ici `dns_backend`. L’historique distingue les deux rôles techniques, sans identifier l’administrateur individuel. Aucun droit supplémentaire.
- **Limites** — Sans preuve d’aperçu, le serveur ne peut garantir qu’un aperçu a eu lieu ni que les deux fichiers sont identiques. Sans version, il ne détecte pas un renommage, une modification de domaines ou un changement de groupe redevenu compatible entre les deux requêtes. Deux imports réussis sur la même liste sont sérialisés. Le dernier remplace les domaines du précédent et les deux restent dans l’historique. Aucune clé d’idempotence ne protège un rejeu. Une répétition réussie crée une nouvelle entrée et de nouveaux identifiants de domaines.
- **Exploitation** — Une erreur SQL avant validation annule toutes les écritures. En cas de perte de réponse ou de rupture de connexion au moment du COMMIT, vérifier l’état avant de répéter la demande. Le proxy peut terminer une décision fondée sur les anciens domaines et la journaliser après l’import. Ses décisions et journaux restent dans deux transactions distinctes.

## Exceptions, groupes et clients

- **Exceptions** — Normaliser comme un domaine individuel. Verrouiller la blacklist cible en lecture partagée avant de créer ou déplacer une exception pour exclure un changement de type concurrent. Le PATCH verrouille la ligne, conserve les champs omis et distingue une portée explicitement nulle avant un seul `UPDATE`. L’index partiel global et la contrainte du couple ciblé arbitrent les doublons.
- **Groupe par défaut** — L’index partiel garantit au plus un groupe par défaut. À partir du groupe initial de 001, l’API préserve ce rôle en interdisant sa suppression ou sa désactivation isolée. Le transfert du rôle s’effectue dans une transaction. Une promotion verrouille les groupes par ID croissant avant de relire la cible. Ce coût linéaire est réservé aux promotions et évite deux transferts simultanés contradictoires. Un échec au COMMIT conserve l’ancien défaut.
- **Associations** — Verrouiller la liste puis le groupe avant de contrôler la compatibilité. Un retrait ne vérifie la dernière whitelist que pour le groupe visé. Les liens sont indépendants et idempotents. Un renommage du groupe peut faire attendre la clé étrangère d’un journal DNS. Le journal conserve le nom observé et la suppression du groupe met seulement sa référence à `NULL`.
- **Clients IP** — Valider une adresse hôte avec `ipaddress` puis laisser la contrainte d’unicité `INET` arbitrer les écritures concurrentes. Rendre les IPv6 mappées en hexadécimal comme Angular. Aucun champ n’accepte `null`, ce qui permet à `COALESCE` de conserver les valeurs omises dans un seul `UPDATE`.
- **Affectation** — Prendre le groupe cible en `FOR SHARE` puis vérifier les whitelists dans une nouvelle requête. Cette lecture après attente tient compte du dernier retrait validé. Le verrou empêche une modification du groupe ou un retrait concurrent de sa dernière whitelist pendant l’affectation.

- **Doublons de clients et d’exceptions** — POST et PATCH réservent la même destination normalisée (IP ou couple portée et domaine) par `pg_advisory_xact_lock`. Une collision de hachage ferait seulement attendre une autre destination. Le PATCH relit les doublons après l’attente dans une instruction distincte. Un conflit attendu donne `409` avant l’UPDATE, sans provoquer le diagnostic SQL d’unicité. Les index uniques restent indispensables pour les autres écrivains. La clé de verrou est un moyen de synchronisation, sans garantie de confidentialité. Les violations hors protocole, les renommages et la journalisation détaillée de paramètres peuvent encore révéler des valeurs. Restreindre l’accès aux traces.
- **Corps JSON** — Limiter le flux à 64 Kio avant décodage, même sans `Content-Length`. Cette marge couvre les petits formulaires unitaires, y compris les noms Unicode échappés. Comparer le nombre de paires JSON au nombre de clés distinctes avant validation Pydantic évite une portée globale involontaire. Les formulaires multipart restent indépendants.
- **Lecture par groupe** — Compter les domaines par liste associée dans la même requête SQL. Le catalogue complet conserve sa jointure externe. Le plan du groupe peut exploiter l’index existant sur `(list_id, domain)`. Son choix dépend des statistiques et de la répartition des données.

## Coordination avec le proxy DNS

**Décision en plusieurs lectures (F01, ouverte).** Le COMMIT du backend publie une modification entière. Dans [`evaluate_query`](../../../dns-proxy/db.py), le proxy lit successivement la fiche, le groupe, les listes puis les exceptions par blacklist. En `READ COMMITTED`, deux instructions d’une décision peuvent voir deux états validés différents. Lors du déplacement d’une exception de A vers B, le lecteur peut observer l’ancienne portée sur A puis la nouvelle sur B. Les deux états complets bloquent la requête, mais la lecture mixte peut l’autoriser. Le même risque concerne une réaffectation suivie d’un changement de liens.

À traiter avec Hugo avant de valider le filtrage concurrent. Utiliser une instruction unique ou un instantané de lecture `REPEATABLE READ` couvrant toute la décision. Les verrous de l’API ne fixent pas l’instantané du lecteur. Rejouer le déplacement concurrent avec le résolveur réel et contrôler la réponse et son journal.

**Référence disparue (F04, ouverte).** `log_query` ouvre une autre transaction. Si le groupe ou la liste a disparu, la nouvelle insertion peut échouer avec `23503`. `ON DELETE SET NULL` conserve seulement les journaux antérieurs. [Le résolveur](../../../dns-proxy/proxy.py) répond alors `SERVFAIL` et sa trace peut inclure IP, domaine et diagnostic. Prévoir côté proxy une reprise limitée aux références disparues en conservant les noms historiques, puis assainir les traces. Un instantané de décision ne règle pas cette seconde course.

## Propositions à valider

- **Activité** — Limiter l’historique aux 100 dernières lignes sur la période autorisée. Refuser avec `403` si la source ne peut être isolée.
- **Traçabilité** — Décider avec l’équipe si un futur audit doit également identifier l’administrateur, en conservant la signification du rôle SQL.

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
