# Vigie DNS — Décisions techniques

Au 27 décembre 2026, le [socle FastAPI](../README.md) fournit deux sondes techniques. La [matrice API](API_COMPATIBILITY.md) suit séparément les opérations Angular, encore à développer. Les choix ci-dessous couvrent aussi les phases futures.

## Décisions retenues côté backend

| Choix | Justification |
|---|---|
| Python 3.12 et Docker | Aligner la version Python sur le proxy et reproduire l’environnement sans installation Python sur Windows. |
| Monolithe modulaire | Déployer un seul service en séparant HTTP, modèles, règles métier et SQL pour faciliter la lecture et les tests. |
| FastAPI, Pydantic, OpenAPI et préfixe `/api` | Décrire les entrées et sorties, limiter les champs exposés selon le public et comparer l’interface générée au contrat Angular. |
| PostgreSQL existant, Psycopg 3 synchrone avec pool | Partager la source de vérité avec le proxy, borner les connexions et garder les transactions explicites. |
| SQL paramétré | Séparer les données des instructions SQL. Choisir les colonnes et sens de tri dans une liste autorisée. |
| Argon2id | Protéger les mots de passe avec un hachage dédié dont le coût mémoire et le temps de calcul seront mesurés dans Docker. |
| Sessions révocables avec expiration et jeton Bearer opaque | Angular transmet le jeton sans le décoder. Le serveur vérifie à chaque appel protégé la validité de la session et les droits du compte. |
| Pytest | Automatiser les scénarios métier et les refus d’accès. Tester sur PostgreSQL isolé les contraintes, les droits et les transactions. |
| V1 sans renouvellement ni téléchargement distant | Couvrir les appels existants et limiter les mécanismes de session et les accès réseau sortants. Une URL distante indique la provenance. |

## Disponibilité du socle

Le pool démarre sans connexion initiale. Docker vérifie le processus avec `/api/health/live`, qui reste accessible pendant une panne SQL. La sonde `/api/health/ready` exécute `SELECT 1` et signale une indisponibilité par HTTP 503. Cette séparation permet de distinguer une panne de l’API d’une difficulté d’accès à la base sans exposer de diagnostic interne.

## Propositions à valider

- **Session** — Durée absolue de 15 minutes (900 secondes), jeton aléatoire de 32 octets et stockage de son empreinte en base. Prévoir un premier compte créé par commande administrative dédiée.
- **Statistiques** — Fenêtre glissante de 24 heures en UTC, 24 tranches horaires, classements de cinq lignes. Compter les décisions DNS, y compris les autorisations suivies d’un échec de résolution. Compter les listes activées et leurs domaines distincts.
- **Activité** — Limiter l’historique aux 100 dernières lignes sur la période autorisée. Refuser avec `403` si la source ne peut être isolée.
- **Filtrage** — Refuser avec `409` un changement incompatible ou la perte de la dernière whitelist utilisable d’un groupe en service. Préserver exactement un groupe par défaut.
- **Imports** — Revalider le fichier à la confirmation, remplacer les domaines en une transaction et inscrire l’administrateur authentifié dans l’historique. Les deux envois actuels ne prouvent pas que la liste est restée inchangée entre eux.

## Décisions à coordonner

### PostgreSQL — Droits à définir avec Hugo avant l’authentification (phase 2)

Le service `list-importer` du [Compose](../../../docker-compose.yml) utilise `dns_backend`, également prévu pour l’API. La [migration initiale](../../../database/migrations/001_initial_schema.sql) attribue à ce rôle la gestion de la configuration, la lecture des journaux et des droits sur les imports. Elle ne crée ni comptes web ni sessions.

Accorder à ce rôle l’accès aux comptes et aux sessions le donnerait aussi à l’importeur. Avant la phase 2, choisir entre deux options et documenter la décision.

- Conserver `dns_backend` pour l’importeur et créer un rôle dédié à l’API.
- Réserver `dns_backend` à l’API et créer un rôle limité aux besoins de l’importeur.

Convenir avec Hugo des identités SQL, des privilèges par table et séquence, des secrets distincts par service et d’une migration numérotée. En phase 2, vérifier sur une base isolée que l’importeur peut importer sans lire ni modifier les comptes et sessions, que l’API ne peut pas écrire dans les journaux DNS et que le proxy conserve ses droits nécessaires.

### Autres arbitrages d’équipe

- **Hugo** — Confirmer les règles de groupe, les cas IDNA, les IP réellement journalisées et la conservation des données. Définir qui assure la purge hors API.
- **Yasmine** — Confirmer les cinq champs de connexion, la durée, les erreurs, les agrégats, la pagination et le traitement des conflits d’import. Décider si une version de liste ou une preuve d’aperçu doit compléter le contrat.
- **Responsable Nginx à confirmer** — Valider HTTPS sur origine commune, conservation du préfixe `/api`, limitation des tentatives, taille des envois et délais compatibles avec Angular (10 secondes par appel, 60 par envoi multipart).
- **Nginx et Hugo** — Définir les mandataires de confiance et vérifier la concordance des IP HTTP et DNS sur deux postes. Documenter NAT, réattribution d’adresses et prise en charge IPv4 et IPv6 avant toute ouverture de l’activité personnelle.
