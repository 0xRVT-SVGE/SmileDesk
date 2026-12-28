# Statut (mis à jour le 28/12/2026)

## Fait
- Recherches, MoSCoW, choix de la stack
- Cahier des charges, PROJECT, ARCHITECTURE, répartition
- J1 (Mourad, `feature/setup`) : `.gitignore`, `requirements.txt`, `.env.example`, projet Django `config` + 5 apps vides, `accounts.User` (`role` DENTIST/SECRETARY, `blank=True`), `UserAdmin`, migration `accounts/0001_initial`, tests `accounts`, mise à jour `PROJECT.md` et `DECISIONS.md`
- J1 (Binôme, `feature/base-template`) : installation de l'environnement, Bootstrap 5.3 local, `base.html`, navbar responsive avec authentification et CSRF, messages Django, tests du template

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
feature/setup, feature/accounts, feature/patients, feature/appointments,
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
