# Statut (mis à jour le 29/12/2026)

## Fait
- Recherches, MoSCoW, choix de la stack
- Cahier des charges, PROJECT, ARCHITECTURE, répartition
- J1 (Mourad, `feature/setup`) : `.gitignore`, `requirements.txt`, `.env.example`, projet Django `config` + 5 apps vides, `accounts.User` (`role` DENTIST/SECRETARY, `blank=True`), `UserAdmin`, migration `accounts/0001_initial`, tests `accounts`, mise à jour `PROJECT.md` et `DECISIONS.md`
- J1 (Binôme, `feature/base-template`) : installation de l'environnement, Bootstrap 5.3 local, `base.html`, navbar responsive avec authentification et CSRF, messages Django, tests du template
- J2 (Mourad, `feature/patients`) : modèles `patients.Patient`, `care.ActType` et `care.PerformedAct` (FK `PROTECT`, dent FDI `CharField(2)` avec `choices`, montants `DecimalField(10, 2)` >= 0, rôle `DENTIST` + cohérence annulation dans `clean()`), `ActTypeAdmin` sans suppression, migrations `patients/0001_initial` et `care/0001_initial`, 15 tests OK
- J2 (Mourad, `feature/accounts`) : `LoginRequiredMiddleware` après `AuthenticationMiddleware`, `/login/` (`LoginView`), `/logout/` (`LogoutView` en POST vers `/login/`), décorateur `accounts/decorators.py` (`role_required`, 403 y compris pour un superuser sans rôle), redirection `/` (`DENTIST`/`SECRETARY` → `/appointments/`, staff sans rôle → `/admin/`, sinon 403), templates autonomes en français `accounts/login.html` et `403.html`, 18 tests ajoutés (33 tests OK, aucun modèle ni migration)
- J3 (Mourad, `feature/patients-pages`) : pages `/patients/` (non archivés, recherche `q` sur nom/prénom/téléphone), `/patients/new/` et `/patients/<id>/edit/` (`is_archived=False`, 404 sinon), `PatientForm` / `DentistPatientForm` (allergies et antécédents `DENTIST` seul, absents et ignorés en POST pour la secrétaire), `services.py`, `@role_required(DENTIST, SECRETARY)` partout, messages PRG distincts, liens actifs de la navbar conservés sur sous-pages, templates `patients/patient_list.html` et `patients/patient_form.html` étendant `base.html`, 25 tests ajoutés (58 tests OK, aucun modèle ni migration)
- J4 (Mourad, `feature/patient-detail`) : fiche patient `/patients/<id>/` (`DENTIST`/`SECRETARY`, 404 si archivé : identité, consentement, allergies en alerte visible, antécédents, lien modifier, modale de confirmation d'archivage sans suppression), `POST /patients/<id>/archive/` (GET refusé 405, `archive_patient()`), partial `care/_patient_acts.html` et `care/services.py` (`get_patient_acts`, `clinical_note` exclue du SQL, du contexte et du HTML pour la secrétaire), liens depuis la liste patients vers la fiche, 10 tests ajoutés (68 tests OK, aucun modèle ni migration)
- J4 (Mourad, `feature/care`) : saisie `/patients/<id>/acts/new/` (`DENTIST`, `act_type` actif, date, dent FDI, prix prérempli depuis le catalogue si vide puis figé, note clinique, praticien forcé à l'utilisateur connecté) et annulation `POST /acts/<id>/cancel/` (`DENTIST`, motif obligatoire, auteur/date, double annulation refusée, GET 405), `care/forms.py`, `care/services.py` (`create_performed_act`, `cancel_performed_act`, métadonnées d'annulation dans `get_patient_acts` sans exposer `clinical_note`), `templates/care/act_form.html`, liens et modale d'annulation dans `care/_patient_acts.html`, 13 tests ajoutés (83 tests OK, aucun modèle ni migration)
- J4 (Mourad, `fix/patients-care`) : redirection vers `/patients/<id>/` après création d'un patient, refus des dates futures (consentement dans `PatientForm`, acte dans `PerformedActForm` et `create_performed_act`), `linebreaksbr` pour allergies, antécédents et note clinique, liens Agenda et Patients affichés dans la navbar seulement si `user.role`, 5 tests ajoutés (88 tests OK, aucun modèle ni migration)
- J5 (Mourad, `feature/payments`) : modèle `payments.Payment` (`amount > 0` contrainte DB `payment_amount_positive`, méthodes `CASH`/`CARD`/`OTHER`, `paid_at=timezone.now`, FK `PROTECT`, cohérence d'annulation dans `clean()`, absent de l'admin), migration `payments/0001_initial`, `payments/services.py` (`balance(patient) -> Decimal` excluant annulations, négatif = avance, `get_patient_payments`, `create_payment`, `cancel_payment`), `payments/forms.py`, vues `/patients/<id>/payments/new/` (D et S, `received_by` forcé, 404 si archivé) et `POST /payments/<id>/cancel/` (D, motif obligatoire, pas de double annulation, GET 405), `templates/payments/payment_form.html`, `templates/payments/_patient_payments.html` (reste dû / avance), avertissement d'archivage dans `patients/patient_detail.html` si solde non nul, 17 tests ajoutés (105 tests OK)
- J5 (Mourad, `feature/backup`) : scripts PowerShell 5.1+ `scripts/backup.ps1` (`pg_dump -Fc --no-owner --no-acl`, écriture via fichier `.tmp`, sans mot de passe dans les fichiers) et `scripts/restore.ps1` (`psql` vérifiant la base vide puis `pg_restore --no-owner --no-acl --exit-on-error --single-transaction`), recherche de `pg_dump`/`pg_restore`/`psql` (`-PgBinDir`, `PATH`, `C:\Program Files\PostgreSQL\*\bin`), messages d'erreur clairs, `*.dump` déjà ignoré dans `.gitignore` (aucune migration, test réel PostgreSQL à exécuter localement)
- J3 (Mourad, `feature/appointments`, fusionné PR #14) : modèle `appointments.Appointment` (`patient`, `dentist` limité au rôle `DENTIST`, `start`, `end`, `reason`, `status`, `created_by`, FK `PROTECT`, `CheckConstraint` `end > start`, `ExclusionConstraint` PostgreSQL `TsTzRange` `[)` + `dentist` hors `CANCELLED`, absent de l'admin), `TsTzRange(Func)`, migration `appointments/0001_initial` avec `BtreeGistExtension()` avant la contrainte, 9 tests ajoutés (9/9 `appointments` OK ; 105 autres tests déjà OK avant correction de `RangeBoundary`)
- J3 (Binôme, `feature/appointments-pages`, fusionné PR #15) : pages `/appointments/` (liste du jour, paramètre `date` aujourd'hui par défaut, date invalide sans 500, filtre dentiste, patient archivé affiché « (archivé) » sans lien) et `/appointments/new/` (`AppointmentForm` avec `duration` >= 1 et 30 min par défaut, `end` calculé, `created_by` forcé, chevauchement vérifié dans `clean()` + `IntegrityError` gérée dans `transaction.atomic`), `@role_required(DENTIST, SECRETARY)` partout, templates `appointments/appointment_list.html` et `appointments/appointment_form.html`, 10 tests ajoutés (aucune migration)
- J6 (Mourad, `fix/robustesse`) : `backups/` ajouté au `.gitignore`, script `static/js/prevent-double-submit.js` chargé par `base.html` pour éviter le double envoi des formulaires POST (réactivation sur `pageshow`), redirection vers la fiche patient après modification, mise à jour `docs/STATUS.md` et `docs/DECISIONS.md` (aucune migration)
- J5 (Mourad, `feature/seed-demo`) : commande `manage.py seed_demo` dans `accounts/management/commands/seed_demo.py` (4 comptes fictifs dont 2 dentistes, 1 secrétaire et 1 admin technique ; 10 types d'actes dont 1 inactif ; 10 patients fictifs dont 1 archivé et cas allergie/soldes variés ; 17 actes réalisés dont 1 annulé et 11 paiements dont 1 annulé créés via les services ; 19 RDV datés par rapport à aujourd'hui et dans la semaine sans chevauchement ; refusée si `DEBUG=False`, mots de passe demandés via `getpass` et validés sans jamais être écrits dans le code, relançable sans doublons, transaction atomique), 6 tests ajoutés dans `accounts/tests.py` (131 tests OK, aucune migration)
- J4 (Mourad, `feature/appointments-edit`, fusionné PR #18) : modification `/appointments/<id>/edit/` (mêmes règles que la création, durée préremplie, patient actuel conservé même archivé, exclusion de soi et des RDV annulés du contrôle de chevauchement, `status`/`created_by` préservés, `IntegrityError` gérée) et changement de statut `POST /appointments/<id>/status/` (`GET` refusé 405, `AppointmentStatusForm`, blocage de la réactivation sur créneau occupé avec message clair sans 500), `@role_required(DENTIST, SECRETARY)` partout, actions ajoutées dans `appointments/appointment_list.html`, lien « Annuler » contextualisé dans `appointments/appointment_form.html`, 13 tests ajoutés (32 tests `appointments` OK ; 144 tests OK au total, aucune migration)
- J6 (Mourad, `fix/agenda`) : correction des 5 bugs agenda/`seed_demo` (fin remise à `None` quand non calculable dans `AppointmentForm.clean()`, `max_value=480` sur la durée, dates bornées à `2000-2100` pour `parse_agenda_date()` et `AppointmentForm.clean_start()`, retrait de `date` dans la recherche de doublon des actes de `seed_demo`, exclusion des dentistes `is_active=False` dans `get_dentists()` sauf le dentiste actuel en édition), 5 tests ajoutés (149 tests OK, aucune migration)
- J6 (Mourad, `feature/agenda-week`) : vue semaine `/appointments/?view=week` (paramètre `date`, semaine du dimanche au samedi, `parse_agenda_view()`, `get_week_bounds()`, `get_week_appointments()` en une requête groupée par jour local, filtre dentiste, navigation précédent/suivant ±7 j et aujourd'hui, bascule jour/semaine conservant `date` et `dentist`, champ caché `view` dans le filtre, en-têtes de jour cliquables vers la vue jour, patient archivé affiché « (archivé) » sans lien, grille Bootstrap 5.3 sans JS ajouté, `@role_required(DENTIST, SECRETARY)`), 7 tests ajoutés (156 tests OK, aucune migration)
- J6 (Mourad, `feature/audit`) : nouvelle app `audit` (`AuditLog` avec `user` en `PROTECT`, `action`, `object_type`, `object_id`, `created_at`, index `(object_type, object_id)`, sans donnée médicale/note/motif), migration `audit/0001_initial`, `audit.services.log(user, action, obj)` appelée dans `transaction.atomic()` pour les 10 événements (patient créé/modifié/archivé, acte créé/annulé, paiement créé/annulé, RDV créé/modifié/statut changé), `AuditLogAdmin` en lecture seule (ni ajout, ni modification, ni suppression), `create_patient`/`update_patient` sortis de `patients/views.py`, `archive_patient(patient, user)` mis à jour dans `patients/views.py` et `seed_demo.py`, `update_appointment`/`update_appointment_status` mis à jour avec `user`, mise à jour `docs/ARCHITECTURE.md`, 12 tests ajoutés (168 tests OK)
- J6 (Mourad, revue des droits et sécurité) : matrice exhaustive `accounts/test_permissions_matrix.py` (17 routes × 4 profils + `staff_no_role`, inventaire via `get_resolver()`, absence d'effet de bord/AuditLog sur POST refusé, absence de note clinique en HTML/contexte/SQL pour la secrétaire, verrouillage serveur `allergies`/`medical_history`, vérification `/admin/` sans exposition métier), `accounts/middleware.py` (`AdminAccessMiddleware` : 403 sur `/admin/` pour utilisateurs connectés non `is_staff`, `/admin/` anonyme géré par Django Admin), `CancelActForm.reason` en liste de choix administratifs prédéfinis (`CANCEL_ACT_REASON_CHOICES`, `<select>` dans `care/_patient_acts.html`), tests `care` et `audit` ajustés (176 tests OK sur le run initial puis 82/82 tests ciblés OK après corrections, aucun modèle ni migration)

- J6 (Binôme, `docs/readme`) : rédaction de `README.md` à partir du dépôt (prérequis, installation Windows, variables `.env` sans secrets, `createsuperuser`, `seed_demo`, tests, sauvegarde/restauration, limites connues) et test réel de `scripts/backup.ps1` / `scripts/restore.ps1` sur une base PostgreSQL vide réussi sous Windows (note ajoutée sur `powershell -ExecutionPolicy Bypass -File` et la création préalable de la base cible vide ; aucune migration)

## En cours
- Modèle `appointments.Appointment`, pages liste/création/édition/statuts, `seed_demo`, restauration testée et `README.md` prêts ; restent à faire : vue semaine et revue des droits
- Restent à faire : restauration testée, reçu non fiscal et RDV depuis la fiche (binôme)

## Bugs
- Corrigés sur `fix/agenda` :
  - Modification d'un RDV avec durée vide ou 0 et début après l'ancienne fin → erreur 500 (`ValueError: no field named 'end'`)
  - Durée sans borne maximale → erreur 500 sur valeur énorme, `100000` minutes acceptée (bornée à `480`)
  - Dates hors `2000-2100` (`/appointments/?date=9999-12-31`, `0001-01-01`) → erreur 500 (traitées comme invalides et refusées pour le début d'un RDV)
  - `seed_demo` relancée un autre jour → duplication des actes et soldes faussés (`date` retirée du filtre de doublon)
  - `get_dentists()` incluait les comptes désactivés (`is_active=False`, désormais exclus sauf le dentiste actuel du RDV modifié)

## Qui fait quoi (répartition v4 du 29/12)
| Module | Mourad | Binôme |
|---|---|---|
| Déjà fusionné | Setup, patients, comptes, actes, paiements, sauvegarde, modèle RDV (`feature/appointments`), `seed_demo` (`feature/seed-demo`), modification et statuts RDV (`feature/appointments-edit`, PR #18) | Template de base, RDV liste et création (`feature/appointments-pages`, PR #15) |
| Reste à faire | `fix/agenda`, vue semaine (`feature/agenda-week`), revue des droits | Restauration testée, README (`docs/readme`), reçu non fiscal, RDV depuis la fiche |
| 01/01 | Ensemble : recette, marge | Ensemble : recette, marge |

## Catalogue
Le catalogue des actes est géré dans `/admin/` (déjà fait).

## Interface entre modules
- `payments.services.balance(patient) -> Decimal` (fait, J5)
- `care/_patient_acts.html` (fait) et `payments/_patient_payments.html` (fait, J5), inclus dans la fiche

## Prochaines tâches
- [x] Mourad : pages patients, fiche, archivage, actes
- [x] Mourad : corrections (`fix/patients-care`)
- [x] Mourad : paiements (`feature/payments`)
- [x] Mourad : sauvegarde (`feature/backup`)
- [x] Mourad : modèle RDV (`feature/appointments`, fusionné PR #14)
- [x] Mourad : données de démo (`feature/seed-demo`, fusionné PR #17)
- [x] Mourad : modification et statuts (`feature/appointments-edit`, fusionné PR #18)
- [x] Mourad : corrections agenda et `seed_demo` (`fix/agenda`)
- [x] Mourad : vue semaine (`feature/agenda-week`)
- [x] Mourad : audit
- [x] Mourad : revue des droits et tests de sécurité
- [x] Binôme : liste et création (`feature/appointments-pages`, fusionné PR #15)
- [x] Binôme : modification et statuts (`feature/appointments-edit`)
- [x] Binôme : restauration testée (`scripts/backup.ps1` / `scripts/restore.ps1` sur base vide sous Windows)
- [x] Binôme : rédaction de `README.md` (`docs/readme`)
- [ ] Binôme : reçu non fiscal
- [ ] Binôme : RDV depuis la fiche patient
- [ ] Optionnel : demander Copilot Student
