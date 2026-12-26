# SmileDesk : cahier des charges

Mourad et son binôme · version 1.0 · 26 décembre 2026

## 1. Contexte et objectif

SmileDesk est une application web pour un cabinet dentaire algérien (1 à 3 dentistes, une secrétaire), aux utilisateurs peu techniques et à la connexion parfois instable. Deux étudiants assistés par IA la réalisent en 7 jours, sans budget, avec des données fictives. Elle doit permettre d’enregistrer un patient, fixer un rendez-vous, noter les actes, encaisser et connaître le reste dû.

## 2. Fonctionnalités

| Module | Contenu | Accepté si |
| --- | --- | --- |
| Connexion | Comptes, deux rôles | Une page interdite reste refusée par son adresse |
| Patients | Recherche, fiche, allergies, consentement | Nom, prénom et téléphone suffisent |
| Rendez-vous | Vues jour et semaine, statuts, annulation | Aucun chevauchement pour un dentiste |
| Actes | Tarifs, praticien, dent FDI, note | Le prix saisi ne change plus |
| Paiements | Acomptes, paiements partiels | Le reste dû est exact |

**Droits.** La secrétaire gère les fiches, les rendez-vous et les encaissements. Elle lit les allergies, les antécédents et la liste des actes avec leur prix, mais pas les notes cliniques. Seul le dentiste saisit ou annule un acte, modifie les données médicales et annule un paiement. Tous les dentistes voient tous les patients. Un administrateur technique gère les comptes et les tarifs.

## 3. Règles de gestion

- Reste dû = actes non annulés − paiements non annulés, en DA. Un résultat négatif est une avance.
- Un acte ou un paiement n’est jamais supprimé : il est annulé avec auteur, date et motif.
- Un patient est archivé. Un téléphone peut être partagé par une famille.

## 4. Exigences et choix techniques

**Sécurité :** mots de passe hachés, droits vérifiés côté serveur, protection CSRF, validation des saisies, session expirée après 30 minutes d’inactivité, secrets hors du dépôt, restauration d’une sauvegarde testée.

**Usage :** interface en français, confirmation après chaque enregistrement, saisie conservée en cas d’erreur, aucun service externe nécessaire, pas de mode hors ligne.

**Technique :** Django 5.2 LTS, templates, Bootstrap 5 local, PostgreSQL. Démonstration en local ; un usage réel demanderait un serveur au cabinet avec HTTPS.

## 5. Priorités

- **Si le MVP fonctionne :** journal d’audit, reçu non fiscal, lien WhatsApp.
- **Exclus :** odontogramme graphique, rappels automatiques, hors ligne, portail patient, arabe, facturation fiscale, CNAS, stock, laboratoire, IA.

## 6. Cadre légal

Les données de santé sont sensibles (loi 18-07, modifiée par la loi 25-11). Aucune donnée réelle n’est utilisée, y compris avec les IA. Avant un usage réel, un juriste ou l’ANPDP doit préciser la formalité requise, le délégué à la protection des données, les registres, la notification des violations, l’hébergement et la conservation. Ce document ne vaut pas avis juridique.

## 7. Planning et livrables

J1 : dépôt et squelette. J2 : modèles et rôles. J3-J4 : patients et rendez-vous. J5 : actes et paiements. J6 : droits, tests, sauvegarde. J7 : marge et démonstration. Livrables : code sur GitHub, documentation, script de sauvegarde, données fictives.

**Recette :** la secrétaire crée un patient et un rendez-vous, le dentiste saisit un acte de 5 000 DA, la secrétaire encaisse 2 000 DA. Le reste dû affiche 3 000 DA et la note clinique lui reste inaccessible.
