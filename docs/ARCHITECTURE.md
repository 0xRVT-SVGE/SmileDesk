# Architecture

## Apps (un module = une app)
| App | Contenu | Dépend de |
|---|---|---|
| `accounts` | `User`, rôles, connexion | rien |
| `audit` | journal d'audit (`AuditLog`, `services.log`) | accounts |
| `patients` | fiche patient, recherche | accounts, audit |
| `appointments` | rendez-vous | accounts, patients, audit |
| `care` | catalogue, actes réalisés | accounts, patients, audit |
| `payments` | paiements, reste dû | accounts, patients, care, audit |

Deux exceptions : la vue de la fiche patient assemble les rendez-vous
(`appointments`), les actes (`care`) et les paiements (`payments`) ; la vue
`/dashboard/` (dans `appointments`) lit `payments.services` (« Encaissé aujourd'hui »
et reste dû) ; la commande `seed_demo` (dans `accounts`) utilise toutes les apps.

Couches : `models.py` (données), `forms.py` (validation), `services.py` (règles métier),
`views.py` (droits et enchaînement), templates (affichage).

## Droits
- `LoginRequiredMiddleware` : toute page exige une connexion par défaut.
- `User.role` = `DENTIST` ou `SECRETARY`, contrôlé par un décorateur `role_required`.
- Compte admin : sans rôle métier, utilise `/admin/` uniquement.
- Les notes cliniques ne sont jamais enregistrées dans l'admin.
- Le journal d'audit (`audit.AuditLog`) est en lecture seule dans l'admin (ni ajout, ni modification, ni suppression, même pour un superutilisateur).

## Modèles
| Modèle | Champs principaux |
|---|---|
| `accounts.User` (AbstractUser) | role |
| `patients.Patient` | last_name*, first_name*, phone*, birth_date, allergies, medical_history, consent_date, is_archived, created_at |
| `appointments.Appointment` | patient, dentist, start, end, reason, status, created_by |
| `care.ActType` | label, default_price, is_active |
| `care.PerformedAct` | patient, dentist, act_type, date, tooth, price, clinical_note, cancelled_at, cancelled_by, cancel_reason |
| `payments.Payment` | patient, amount, method, paid_at, received_by, cancelled_at, cancelled_by, cancel_reason |
| `audit.AuditLog` | user, action, object_type, object_id, created_at |

\* obligatoire. Toutes les clés étrangères : `on_delete=PROTECT`.

## Règles
- Statuts RDV : `SCHEDULED`, `ARRIVED`, `IN_TREATMENT` (« En soins »), `AWAITING_PAYMENT`
  (« Attente de paiement »), `DONE`, `ABSENT`, `CANCELLED`. Durée par défaut : 30 min.
- Contrainte unique partielle PostgreSQL `appointment_one_in_treatment_per_dentist` :
  un seul rendez-vous `IN_TREATMENT` par dentiste.
- Flux cabinet sur `/dashboard/` (`POST /appointments/<id>/transition/`) avec
  `select_for_update` (ordre constant `User` puis `Appointment` avec `of=("self",)`),
  audit `APPOINTMENT_STATUS_CHANGED`, refus des transitions invalides et capture
  d'`IntegrityError` sans erreur 500 :
  - `SCHEDULED -> ARRIVED` : S uniquement.
  - `ARRIVED -> IN_TREATMENT` : S ou le dentiste du RDV.
  - `IN_TREATMENT -> ARRIVED` : S uniquement (« Remettre en attente »).
  - `IN_TREATMENT -> AWAITING_PAYMENT` : dentiste du RDV uniquement (« Terminer la séance »).
  - `AWAITING_PAYMENT -> DONE` : S uniquement (« Clôturer »).
- L'agenda (`/appointments/`, `/appointments/<id>/status/`, `/appointments/<id>/edit/`)
  ne permet ni de choisir ni de quitter `IN_TREATMENT` et `AWAITING_PAYMENT` (badge seul) ;
  la modification de ces RDV est refusée.
- Tableau de bord `/dashboard/` : affiche les RDV du jour plus tout RDV resté
  `IN_TREATMENT` ou `AWAITING_PAYMENT`, aucune note clinique ni antécédent médical
  (allergies chargées uniquement pour le dentiste). « Encaissé aujourd'hui » est
  réservé à la secrétaire (non calculé et absent du contexte pour le dentiste).
- Retour contextuel `?from=dashboard` : seuls les liens issus de `/dashboard/`
  (fiche patient, saisie d'acte, encaissement) ajoutent `?from=dashboard`. Seule la
  valeur exacte `"dashboard"` est acceptée (aucun paramètre `next` ni URL utilisateur,
  pas de redirection ouverte) et propagée sur la fiche, la saisie/annulation d'acte,
  la saisie/annulation de paiement et la création de RDV depuis la fiche (erreurs de
  formulaire et liens « Annuler » inclus). Sans ce paramètre, le comportement par
  défaut ne change pas.
- `end > start`. Pas de chevauchement pour un même dentiste (hors annulés) :
  contrôle explicite dans le formulaire (message clair) et `ExclusionConstraint` PostgreSQL
  (extension `btree_gist`, app `django.contrib.postgres`) contre les saisies simultanées.
- Pas de rendez-vous dans le passé : `AppointmentForm.clean_start()` refuse un début
  antérieur à maintenant moins 15 min (tolérance pour un patient sans RDV) à la création,
  et à la modification seulement si le début change (comparaison à la minute), afin de
  pouvoir corriger le motif d'un ancien RDV. L'attribut HTML `min` est posé sur le champ
  `datetime-local` à la création uniquement et recalculé à chaque affichage. La règle
  n'est pas dans `Appointment.clean()` car `seed_demo` crée des RDV passés. En GET sur
  `/appointments/new/`, `?date=` est ignoré si le jour est passé ; pour aujourd'hui, si
  09:00 est passé, le prochain quart d'heure est proposé (rien s'il tombe le lendemain).
- Dent (FDI), facultative : 11-18, 21-28, 31-38, 41-48, 51-55, 61-65, 71-75, 81-85.
- `price` est copié du catalogue à la saisie, puis ne change plus avec lui.
- Dates de naissance, de consentement et d'acte : jamais dans le futur.
- `amount > 0`. Modes : espèces, carte (CIB/Edahabia), autre. `paid_at` : date de saisie.
- Reste dû = actes non annulés - paiements non annulés. Négatif = avance.
- Patient archivé : fiche, actes et paiements en 404 tant qu'il est archivé ; ses RDV restent dans l'agenda, sans lien. Il peut être désarchivé depuis `/patients/archived/`.

## Contrat des pages (remplace le contrat API)
D = dentiste, S = secrétaire.

| URL | Méthode | Rôles | Entrées |
|---|---|---|---|
| `/login/` | GET, POST | public | username, password |
| `/logout/` | POST | D, S, admin | |
| `/password/` | GET, POST | connectés | old_password, new_password1, new_password2 |
| `/` | GET | connectés | D, S : agenda ; compte technique : `/admin/` ; sinon 403 |
| `/patients/` | GET | D, S | `q` |
| `/patients/archived/` | GET | D, S | nom, prénom, téléphone (aucune donnée médicale) |
| `/patients/new/`, `/patients/<id>/edit/` | GET, POST | D, S | fiche ; allergies et antécédents : D seul |
| `/patients/<id>/` | GET | D, S | notes cliniques : D seul (404 si archivé) |
| `/patients/<id>/archive/` | POST | D, S | |
| `/patients/<id>/unarchive/` | POST | D, S | 404 si inexistant ou actif |
| `/appointments/` | GET | D, S | date, view (day/week), dentist |
| `/dashboard/` | GET | D, S | RDV du jour + `IN_TREATMENT`/`AWAITING_PAYMENT`, encaissé du jour (S seul), allergies (D seul), reste dû (S), aucune note clinique |
| `/appointments/new/`, `/appointments/<id>/edit/` | GET, POST | D, S | patient, dentist, start, durée, reason (`GET /appointments/new/` : `patient`, `date` optionnels ; édition refusée si `IN_TREATMENT`/`AWAITING_PAYMENT`) |
| `/appointments/<id>/status/` | POST | D, S | status (hors `IN_TREATMENT`/`AWAITING_PAYMENT`) |
| `/appointments/<id>/transition/` | POST | D, S | status (transitions et droits stricts du flux cabinet) |
| `/patients/<id>/acts/new/` | GET, POST | D | act_type, date, tooth, price, clinical_note |
| `/acts/<id>/cancel/` | POST | D | reason |
| `/patients/<id>/payments/new/` | GET, POST | D, S | amount, method |
| `/payments/summary/` | GET | D, S | date |
| `/payments/<id>/receipt/` | GET | D, S | |
| `/payments/<id>/cancel/` | POST | D | reason |
| `/admin/` | | admin | comptes, catalogue, journal d'audit (lecture seule) |

Le formulaire de la secrétaire ne contient pas les champs réservés au dentiste :
les masquer en HTML ne suffit pas.

## Sécurité et exploitation
- Session : `SESSION_COOKIE_AGE=1800`, `SESSION_SAVE_EVERY_REQUEST=True`.
- `.env` : SECRET_KEY, DEBUG, DB_NAME, DB_USER, DB_PASSWORD, DB_HOST, DB_PORT, ALLOWED_HOSTS.
- En développement et en démonstration locale : `DEBUG=True` (fichiers statiques servis par `runserver`).
- `audit.services.log(user, action, obj)` enregistre les actions métier (patient créé/modifié/archivé/désarchivé, acte créé/annulé, paiement créé/annulé, RDV créé/modifié/statut changé) dans la même transaction, sans donnée médicale, note ni motif.
- Sauvegarde `pg_dump -Fc`, restauration testée avec `pg_restore` dans une base vide.
- Blocage de connexion : après 5 échecs pour le même couple identifiant + IP, refus HTTP 429 pendant 15 minutes via le cache Django (remise à zéro après réussite).
