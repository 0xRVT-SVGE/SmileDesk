Fiche synthèse — SmileDesk (binôme 2 étudiants, 7 jours, IA)

Fonctionnalités MVP — 5 blocs stricts (1 ligne chacune)

# Fonctionnalité Contenu
1 Auth & rôles Django Auth, groupes Admin / Dentiste / Secrétaire, permissions par vue + filtrage queryset par rôle
2 Patients CRUD, recherche, fiche administrative, antécédents
3 Rendez-vous CRUD, statuts, contrôle de non-chevauchement par praticien
4 Dossier clinique + actes Consultations datées, diagnostic, plan ; catalogue d'actes (code, libellé, prix, durée) + actes réalisés
5 Facturation + paiements Facture avec lignes d'actes, paiements partiels, statut auto ; prix historique figé dans LigneFacture

Plus tard (hors 7 j) : devis, documents/radios, PWA/offline, tableau de bord, journal d'audit, DICOM, portail patient, multi-cabinet.

Problèmes clés (gravité 1–5)

Problème Gravité Traitement 7 j
Débordement du périmètre (5 blocs + options) 5 Arbitrage strict : 5 blocs, rien d'autre
Synchronisation offline & conflits 5 Écartée : serveur = source unique de vérité, bouton « Réessayer »
Coupure pendant une écriture 5 Confirmation après chaque opération + formulaire conservé en cas d'erreur
Fuite de données de santé 5 Auth + permissions par objet + filtrage queryset
Concurrence SQLite (database is locked) 4 Évité : PostgreSQL dès J1
Auth/RBAC à construire si FastAPI+SPA 4 Évité : Django Auth + Groups natifs
Conformité ANPDP (loi 18-07 modifiée par 25-11) 4 Vérification juridique en parallèle, hors code
HTTP sans TLS sur LAN 4 HTTPS y compris sur LAN (identifiants + données santé)
Montants en float 3 DECIMAL(10,2) + snapshot prix dans LigneFacture
Coordination binôme 3 1 dépôt, PR courtes, merge quotidien

Solutions retenues

· Framework : Django 5.2 LTS (support sécurité jusqu'à avril 2028) — auth, admin, migrations, ORM fournis.
· Base de données : PostgreSQL dès J1, en dev comme en prod — évite toute migration en cours de projet et répond au choix du professeur.
· Frontend : Django Templates + Bootstrap 5 ; HTMX uniquement si le MVP est fini.
· Authentification : Django Auth + Group/Permission + @permission_required et filtrage des querysets par rôle (un dentiste ne voit que ses patients/dossiers).
· Modèle (9 entités) : User, Patient, RendezVous, Consultation, Acte, ActeRealise, Facture, LigneFacture, Paiement. LigneFacture conserve le prix historique de l'acte ; DECIMAL(10,2) partout ; suppression logique.
· Fichiers : hors MVP. Règles notées pour plus tard : stockage hors web root, vue authentifiée, hash SHA-256, validation type/taille.
· Offline / PWA : hors MVP. Fallback : confirmation après opération, formulaire conservé en cas d'erreur, bouton « Réessayer ».
· Déploiement : serveur local au cabinet derrière HTTPS (LAN) ; Render/PythonAnywhere free seulement si URL publique exigée.
· Sauvegardes : pg_dump quotidien + copie externe chiffrée ; restauration testée au J7.

Plan 7 jours (rappel)

Jour Travail
J1 Django 5.2 + PostgreSQL + modèles + migrations + auth/rôles
J2 Patients
J3 Rendez-vous
J4 Dossiers cliniques + actes
J5 Facturation + paiements
J6 Interface, permissions par objet, intégration, tests
J7 Corrections, test de restauration, déploiement, démo

Contradictions / points non vérifiés

· ANPDP : déclaration ou autorisation pour données de santé ? Texte exact à vérifier auprès de l'ANPDP.
· Résidence des données vs sauvegarde Europe : production Algérie + copie chiffrée Europe possiblement soumise à autorisation ANPDP — à valider juridiquement.
· « Données de santé obligatoirement en Algérie » : issu d'un README étudiant, pas du texte officiel.
· SQLite WAL « acceptable pour 1–3 utilisateurs » : rejeté — WAL ne lève pas la limite d'une seule écriture simultanée et ne fonctionne pas sur FS réseau ; le professeur l'a explicitement déconseillé.
· PWA = hors ligne : simplification — le service worker exige HTTPS et la synchro doit être conçue explicitement.
· Sources commerciales (Symloop) : chiffres indicatifs, à recouper.

Sources les plus fiables

1. Loi 18-07 / 25-11 & ANPDP (CMS Expert Guide) : https://cms.law/en/int/expert-guides/cms-expert-guide-to-data-protection-and-cyber-security-laws/algeria2
2. Django docs — auth, admin, permissions, migrations : https://docs.djangoproject.com/en/stable/topics/auth/
3. Django — versions supportées (5.2 LTS) : https://www.djangoproject.com/download/
4. Django vs FastAPI : https://www.stanza.dev/compare/django-vs-fastapi
5. SQLite — WAL et concurrence : https://www.sqlite.org/wal.html
6. PostgreSQL — concurrence MVCC : https://www.postgresql.org/docs/current/mvcc.html
7. django-pwa (HTTPS, service worker) : https://github.com/silviolleite/django-pwa

Verdict : application de gestion dentaire cohérente et défendable — Django 5.2 LTS + PostgreSQL + permissions correctement implémentées. Pas de PWA, pas d'offline, pas de documents en 7 jours.