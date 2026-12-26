# SmileDesk

## Objectif
Gérer un cabinet dentaire algérien (1 à 3 dentistes, 1 secrétaire) : patients,
rendez-vous, actes, paiements. Projet étudiant en binôme, 7 jours, données fictives.

## MVP
1. Connexion et rôles (dentiste, secrétaire ; admin = compte technique)
2. Patients
3. Rendez-vous
4. Actes réalisés (dent FDI en simple champ)
5. Paiements et reste dû

Should (si le MVP fonctionne) : audit minimal, reçu imprimable non fiscal, lien WhatsApp.
Exclus : odontogramme graphique, rappels automatiques, hors-ligne, portail patient,
arabe/RTL, facture fiscale, CNAS, stock, labo, IA.

## Stack
Django 5.2 LTS, templates, Bootstrap 5, PostgreSQL, Python 3.12 ou 3.13
(même version sur les deux machines). `LANGUAGE_CODE="fr"`, `TIME_ZONE="Africa/Algiers"`.

## Terminé quand
La secrétaire crée un patient et un RDV, le dentiste saisit un acte de 5 000 DA,
la secrétaire encaisse 2 000 DA, le reste dû affiche 3 000 DA, et la secrétaire
ne peut pas lire la note clinique. Les tests passent et une restauration a été testée.
