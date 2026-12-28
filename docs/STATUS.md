# Statut (mis à jour le 28/12/2026)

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

## En cours
- Binôme : modèle `Appointment` (`feature/appointments`)

## Bugs
- Aucun

## Qui fait quoi (répartition du 28/12)
| Jour | Mourad | Binôme |
|---|---|---|
| J3 (28/12) | Patients : liste, recherche, création, modification | RDV : modèle, contrainte, liste du jour, création |
| J4 (29/12) | Fiche patient, archivage ; actes : saisie, annulation | RDV : modification, statuts, vue semaine |
| J5 (30/12) | Paiements : modèle, reste dû, saisie, annulation | Données de démo, script de sauvegarde |
| J6 (31/12) | Revue des droits, tests de sécurité | Restauration testée, brouillon du README |
| J7 (01/01) | Ensemble : recette, README, marge | Ensemble : recette, README, marge |

## Branches
feature/setup, feature/accounts, feature/patients, feature/patients-pages, feature/patient-detail, feature/appointments,
feature/care, feature/payments, feature/base-template
Le catalogue des actes est géré dans `/admin/` (déjà fait).

## Interface entre modules
- `payments.services.balance(patient) -> Decimal` (Mourad, J5)
- `care/_patient_acts.html` (J4) et `payments/_patient_payments.html` (J5), inclus dans la fiche

## Prochaines tâches
- [x] Mourad : pages patients
- [ ] Binôme : modèle et pages des rendez-vous
- [ ] Optionnel : demander Copilot Student
