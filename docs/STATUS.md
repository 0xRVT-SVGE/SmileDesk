# Statut (mis à jour le 28/12/2026)

## Fait
- Recherches, MoSCoW, choix de la stack
- Cahier des charges, PROJECT, ARCHITECTURE, répartition
- J1 (Mourad, `feature/setup`) : `.gitignore`, `requirements.txt`, `.env.example`, projet Django `config` + 5 apps vides, `accounts.User` (`role` DENTIST/SECRETARY, `blank=True`), `UserAdmin`, migration `accounts/0001_initial`, tests `accounts`, mise à jour `PROJECT.md` et `DECISIONS.md`
- J1 (Binôme, `feature/base-template`) : installation de l'environnement, Bootstrap 5.3 local, `base.html`, navbar responsive avec authentification et CSRF, messages Django, tests du template
- J2 (Mourad, `feature/patients`) : modèles `patients.Patient`, `care.ActType` et `care.PerformedAct` (FK `PROTECT`, dent FDI `CharField(2)` avec `choices`, montants `DecimalField(10, 2)` >= 0, rôle `DENTIST` + cohérence annulation dans `clean()`), `ActTypeAdmin` sans suppression, migrations `patients/0001_initial` et `care/0001_initial`, 15 tests OK
- J2 (Mourad, `feature/accounts`) : `LoginRequiredMiddleware` après `AuthenticationMiddleware`, `/login/` (`LoginView`), `/logout/` (`LogoutView` en POST vers `/login/`), décorateur `accounts/decorators.py` (`role_required`, 403 y compris pour un superuser sans rôle), redirection `/` (`DENTIST`/`SECRETARY` → `/appointments/`, staff sans rôle → `/admin/`, sinon 403), templates autonomes en français `accounts/login.html` et `403.html`, 18 tests ajoutés (33 tests OK, aucun modèle ni migration)
- J3 (Mourad, `feature/patients-pages`) : pages `/patients/` (non archivés, recherche `q` sur nom/prénom/téléphone), `/patients/new/` et `/patients/<id>/edit/` (`is_archived=False`, 404 sinon), `PatientForm` / `DentistPatientForm` (allergies et antécédents `DENTIST` seul, absents et ignorés en POST pour la secrétaire), `services.py`, `@role_required(DENTIST, SECRETARY)` partout, messages PRG distincts, liens actifs de la navbar conservés sur sous-pages, templates `patients/patient_list.html` et `patients/patient_form.html` étendant `base.html`, 25 tests ajoutés (58 tests OK, aucun modèle ni migration)

## En cours
- Rien

## Bugs
- Aucun

## Qui fait quoi
| Jour | Mourad | Binôme |
|---|---|---|
| J1 | .gitignore, .env.example, squelette, apps, urls, User + role | Installation, puis base.html (Bootstrap local), menu et tests |
| J2 | Ensemble : modèles. Puis patients + care ; connexion et role_required | Ensemble : modèles. Puis appointments (contrainte) + payments |
| J3 | Patients : liste, recherche, création | RDV : création, modification, statuts |
| J4 | Fiche patient, droits ; catalogue des actes | Agenda jour/semaine, tests de chevauchement |
| J5 | Actes : saisie, annulation ; intégration à la fiche | Paiements, reste dû, annulation |
| J6 | Revue des droits et tests de sécurité | Sauvegarde/restauration, données de démo |
| J7 | Ensemble : scénario de recette | Ensemble : README, marge |

## Branches
feature/setup, feature/accounts, feature/patients, feature/patients-pages, feature/appointments,
feature/care, feature/payments, feature/base-template

## Interface entre modules (à créer J2)
- `payments.services.balance(patient) -> Decimal`
- `payments/_patient_payments.html` et `care/_patient_acts.html`, inclus dans la fiche

## Prochaines tâches
- [ ] Demander Copilot Student (les deux)
- [x] Installer Python (3.14.5 standard, pas `3.14t`), PostgreSQL (18), Git (mêmes versions à confirmer avec le binôme)
- [x] J1 selon le tableau

## À confirmer
- Binôme : stack, droits, annulation réservée au dentiste, répartition
