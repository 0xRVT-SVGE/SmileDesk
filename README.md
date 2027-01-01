# SmileDesk

Application web de gestion d'un cabinet dentaire (patients, rendez-vous, actes réalisés, paiements et reste dû), développée en binôme avec uniquement des données fictives.

## Stack technique

- **Python** : 3.14
- **Framework** : Django 5.2 LTS (`django>=5.2.8,<5.3`)
- **Base de données** : PostgreSQL 18 (`psycopg[binary]`)
- **Configuration** : `python-dotenv`
- **Interface** : templates Django et Bootstrap 5.3 en fichiers locaux (`static/vendor/bootstrap/`)
- **Langue et fuseau horaire** : `fr`, `Africa/Algiers` (`USE_TZ = True`)

### Applications Django

- `accounts` : modèle `User` (rôles `DENTIST` / `SECRETARY`, compte technique admin sans rôle), authentification, décorateur `role_required`, commande `seed_demo`.
- `patients` : fiches patients, recherche, création, modification et archivage.
- `appointments` : agenda (vues jour et semaine, filtre par dentiste), création, modification et changement de statut des rendez-vous, contrainte anti-chevauchement PostgreSQL.
- `care` : catalogue des actes (`ActType`, géré dans `/admin/`), actes réalisés (`PerformedAct`) et annulation (notes cliniques réservées au dentiste).
- `payments` : paiements (`Payment`), annulation, calcul du reste dû (`payments.services.balance`) et caisse du jour (`/payments/summary/`).
- `audit` : journal des actions métier (`AuditLog`), consultable en lecture seule dans `/admin/`.

## Prérequis

- **Windows** avec PowerShell (les scripts `.ps1` sont compatibles PowerShell 5.1+)
- **Python 3.14**
- **PostgreSQL 18** (service démarré, avec les outils `psql`, `pg_dump` et `pg_restore` dans le `PATH`, dans `C:\Program Files\PostgreSQL\*\bin`, ou via `-PgBinDir`)
- **Git**

> La migration `appointments/0001_initial.py` active l'extension PostgreSQL `btree_gist` (`BtreeGistExtension`) pour la contrainte d'exclusion anti-chevauchement (`appointment_no_overlap_per_dentist`). L'utilisateur PostgreSQL doit avoir les droits nécessaires pour activer cette extension (et créer la base de test pour `manage.py test`).

## Installation sous Windows (PowerShell)

```powershell
# 1. Cloner le dépôt et se placer à la racine
git clone <url-du-depot>
cd SmileDesk

# 2. Créer et activer l'environnement virtuel
python -m venv .venv
.venv\Scripts\Activate.ps1

# 3. Installer les dépendances
pip install -r requirements.txt

# 4. Créer le fichier de configuration local
Copy-Item .env.example .env
# Puis éditer .env pour renseigner les variables (voir ci-dessous)

# 5. Appliquer les migrations sur PostgreSQL
python manage.py migrate

# 6. Lancer le serveur de développement
python manage.py runserver
```

L'application est ensuite accessible sur `http://127.0.0.1:8000/`.

Les seules dépendances Python du projet (`requirements.txt`) sont :
- `django>=5.2.8,<5.3`
- `psycopg[binary]`
- `python-dotenv`

## Variables d'environnement (`.env`)

Le projet charge `.env` à la racine via `python-dotenv` (`config/settings.py`). Le fichier modèle est `.env.example`.

| Variable | Rôle | Remarque |
| --- | --- | --- |
| `SECRET_KEY` | Clé secrète Django | **Obligatoire** (lève `ImproperlyConfigured` si absente ou vide) |
| `DEBUG` | Mode debug Django | `False` par défaut ; vrai pour `true`, `1` ou `yes`. Mettre `DEBUG=True` en développement/démonstration locale (fichiers statiques servis par `runserver` et commande `seed_demo` autorisée) |
| `DB_NAME` | Nom de la base PostgreSQL | Obligatoire pour se connecter à la base |
| `DB_USER` | Utilisateur PostgreSQL | Obligatoire pour se connecter à la base |
| `DB_PASSWORD` | Mot de passe PostgreSQL | Ne jamais commiter |
| `DB_HOST` | Hôte du serveur PostgreSQL | Exemple dans `.env.example` : `127.0.0.1` |
| `DB_PORT` | Port du serveur PostgreSQL | Exemple dans `.env.example` : `5432` |
| `ALLOWED_HOSTS` | Hôtes autorisés, séparés par des virgules | Exemple dans `.env.example` : `localhost,127.0.0.1` |

> Le fichier `.env` est ignoré par Git (`.gitignore`) : ne jamais y commiter de secrets.

### Sessions et authentification

- `LoginRequiredMiddleware` exige une connexion sur toutes les pages par défaut (redirection vers `/login/`).
- Expiration de session : `SESSION_COOKIE_AGE = 1800` (30 minutes), renouvelée à chaque requête (`SESSION_SAVE_EVERY_REQUEST = True`).
- Déconnexion en `POST` sur `/logout/` vers `/login/`.
- Après 5 échecs sur `/login/` (même identifiant et même adresse IP), la connexion est refusée pendant 15 minutes (HTTP 429). Le compteur est gardé en mémoire : il repart à zéro au redémarrage du serveur.
- Chaque utilisateur connecté peut changer son mot de passe sur `/password/`.

## Compte administrateur (`createsuperuser`)

```powershell
python manage.py createsuperuser
```

Un compte créé par `createsuperuser` n'a pas de rôle métier par défaut :
- après connexion, `/` le redirige vers `/admin/` ;
- les pages métier (`/patients/`, `/appointments/`, actes, paiements) lui renvoient `403`.

Dans `/admin/`, vous pouvez :
- créer ou modifier les comptes métier en choisissant leur champ **rôle** (`DENTIST` ou `SECRETARY`) ;
- gérer le catalogue des types d'actes (`care.ActType`) ;
- consulter le journal d'audit (lecture seule).

Les modèles métier sensibles (`Patient`, `Appointment`, `PerformedAct`, `Payment`) ne sont pas enregistrés dans l'admin.

## Données de démonstration (`seed_demo`)

```powershell
python manage.py seed_demo
```

- **Refusée si `DEBUG=False`** (erreur `CommandError`).
- **Mots de passe** : demandés de façon interactive via `getpass` (avec confirmation et validation via `AUTH_PASSWORD_VALIDATORS`), jamais écrits dans le code.
- **Transaction atomique et relançable sans doublons**.
- Contenu fictif créé :
  - **4 comptes** : `dr_amrani` (dentiste), `dr_benali` (dentiste), `sec_nadia` (secrétaire), `admin_demo` (admin technique sans rôle) ;
  - **10 types d'actes** (dont 1 inactif : `Blanchiment fauteuil (ancien tarif)`) ;
  - **10 patients fictifs** (dont 1 archivé et des cas d'allergie / soldes variés) ;
  - **17 actes réalisés** (dont 1 annulé) et **11 paiements** (dont 1 annulé) créés via les services métier ;
  - **19 rendez-vous** datés par rapport au jour d'exécution (sur la semaine courante, sans chevauchement).

## Vérifications et tests

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

- Les tests s'exécutent sur PostgreSQL (notamment pour la contrainte `ExclusionConstraint` avec `btree_gist`). Vérifiez que le service PostgreSQL est démarré et que l'utilisateur configuré dans `.env` peut créer la base de test et l'extension `btree_gist`.

## Sauvegarde et restauration PostgreSQL

Les scripts PowerShell `scripts/backup.ps1` et `scripts/restore.ps1` **ne lisent pas `.env`**. Ils utilisent leurs paramètres, ou à défaut les variables d'environnement de session (`PGDATABASE`/`DB_NAME`, `PGHOST`/`DB_HOST`, `PGPORT`/`DB_PORT`, `PGUSER`/`DB_USER`, avec `127.0.0.1` et `5432` par défaut).

Aucun mot de passe n'est enregistré dans les scripts ni passé en argument : utilisez `PGPASSWORD` dans la session, un fichier `pgpass.conf`, ou la saisie interactive de PostgreSQL.

Les fichiers `*.dump` et le dossier `backups/` sont ignorés par Git (`.gitignore`).

> Sous Windows, la politique d'exécution PowerShell par défaut peut bloquer les scripts `.ps1` (`PSSecurityException`). Dans ce cas, lancez-les avec `powershell -ExecutionPolicy Bypass -File ...` (comme dans les exemples ci-dessous).

### Sauvegarde (`scripts/backup.ps1`)

Exécute `pg_dump -Fc --no-owner --no-acl` dans un fichier temporaire `.tmp`, vérifie qu'il n'est pas vide, puis le renomme vers le fichier final (dans `backups/smiledesk_<horodatage>.dump` par défaut).

Paramètres disponibles : `-Database`, `-User`, `-DbHost`, `-Port`, `-OutputDir`, `-OutputFile`, `-PgBinDir`.

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1 -Database smiledesk -User smiledesk_user
```

Avec un dossier binaire PostgreSQL explicite :

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\backup.ps1 -Database smiledesk -User smiledesk_user -OutputDir backups -PgBinDir "C:\Program Files\PostgreSQL\18\bin"
```

### Restauration (`scripts/restore.ps1`)

Vérifie que le fichier `.dump` existe et n'est pas vide, contrôle via `psql` que la base cible **ne contient aucune table** hors `pg_catalog` et `information_schema`, puis lance `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`.

Paramètres disponibles : `-DumpFile` (obligatoire), `-TargetDatabase` (obligatoire), `-User`, `-DbHost`, `-Port`, `-PgBinDir`.

```powershell
# Créer d'abord une base vide (exemple avec psql)
psql -U postgres -c "CREATE DATABASE smiledesk_restore OWNER smiledesk_user;"

# Restaurer le dump dans cette base vide
powershell -ExecutionPolicy Bypass -File .\scripts\restore.ps1 -DumpFile .\backups\smiledesk_20261229_120000.dump -TargetDatabase smiledesk_restore -User smiledesk_user
```

En cas d'erreur, `--single-transaction` annule l'opération. Vérifiez que la base cible existe déjà et est vide, ainsi que les droits de l'utilisateur PostgreSQL sur celle-ci (en particulier pour restaurer l'extension `btree_gist`).

> Si `scripts\backup.ps1` et `scripts\restore.ps1` sont déjà autorisés par votre politique PowerShell, vous pouvez les appeler directement sans `powershell -ExecutionPolicy Bypass -File`.

## Limites connues

- **Caisse** : annuler un ancien paiement modifie le total du jour où il avait été encaissé.
- **Exécution PowerShell sous Windows** : la politique d'exécution par défaut bloque les scripts `.ps1` (utiliser `powershell -ExecutionPolicy Bypass -File ...` ou adapter la politique).
- **Patients archivés** : un patient archivé renvoie `404` sur sa fiche, ses actes et ses paiements tant qu'il n'est pas désarchivé depuis `/patients/archived/` ; s'il lui reste une dette, elle apparaît dans la caisse mais ne peut plus être encaissée tant qu'il est archivé. Ses rendez-vous restent visibles dans l'agenda avec la mention « (archivé) » et sans lien vers la fiche.
- **Conservation des données** : aucune suppression de patient, d'acte réalisé ou de paiement (archivage ou annulation uniquement).
- **Déploiement** : les fichiers statiques sont servis par `runserver` uniquement lorsque `DEBUG=True` ; aucune configuration de serveur WSGI ni de `collectstatic` de production n'est incluse dans le dépôt.
- **Hors périmètre MVP** : pas de facture fiscale, pas d'odontogramme graphique, pas de rappels automatiques, pas de mode hors-ligne, pas de portail patient, pas d'arabe/RTL, pas de CNAS, pas de stock, pas de laboratoire, pas d'IA.
