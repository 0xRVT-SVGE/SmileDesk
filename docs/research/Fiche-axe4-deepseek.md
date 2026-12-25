Fiche synthèse — App web de gestion de cabinet dentaire (MVP 10 semaines)

Fonctionnalités (1 ligne chacune)

· Authentification & rôles : comptes Admin / Dentiste / Secrétaire avec permissions par objet.
· Patients : CRUD, recherche, fiche administrative et antécédents.
· Agenda & rendez-vous : création, statuts, contrôle de non-chevauchement par praticien.
· Dossier clinique : consultations datées, diagnostic, plan de traitement.
· Actes : catalogue tarifaire (code, libellé, prix, durée) + actes réalisés par consultation.
· Devis : lignes par acte, statut (brouillon/envoyé/accepté/refusé), conversion en facture.
· Factures & paiements : facture par patient, paiements partiels, statut automatique.
· Documents : upload radios/documents (JPEG/PNG/PDF), accès protégé par authentification.
· Tableau de bord : indicateurs simples (RDV du jour, impayés, activité).
· Journal d'audit : traçabilité des accès/modifications sensibles.

Problèmes clés (gravité 1-5)

· Synchronisation offline & conflits (5) : risque de RDV dupliqués ou dossiers écrasés.
· Coupure pendant une écriture (5) : perte de saisie (motif, note, paiement).
· Fichiers radios exposés (5) : fuite de données de santé, non-conformité.
· Auth/RBAC à construire si FastAPI+SPA (4) : retards et failles probables.
· Conformité ANPDP (4) : déclaration/autorisation obligatoire pour données de santé.
· HTTP sans TLS (4) : PWA non installable, données en clair.
· SQLite + écritures concurrentes (3) : erreurs "database is locked".
· Montants en float (3) : erreurs d'arrondi comptable.
· DICOM/imagerie lourde (3) : complexité hors périmètre MVP.
· Coordination binôme (3) : risque de retard d'intégration.

Solutions retenues

· Architecture : monolithe Django + HTMX + PWA légère (1 dépôt, 1 déploiement).
· Base : PostgreSQL en production, SQLite en dev/démo.
· Auth : Django auth + groupes/permissions + filtrage des querysets par rôle.
· Fichiers : stockage local hors web root, servis via vue authentifiée, métadonnées en base, hash SHA-256.
· Offline : service worker + cache lecture + file d'écriture pour RDV/notes (pas de facturation offline).
· Déploiement : serveur local au cabinet en production (indépendant d'Internet) ; VPS algérien pour démo/secours.
· Sauvegardes : pg_dump + restic chiffré, restauration testée.
· Modèle : montants en DECIMAL(10,2), snapshot des prix, statuts normalisés, suppression logique.
· Périmètre : pas de DICOM, pas de portail patient, pas de multi-cabinet.

Contradictions / non vérifié

· Résidence des données vs sauvegarde Europe : production en Algérie + copie chiffrée en Europe recommandée par Symloop, mais transfert transfrontalier potentiellement soumis à autorisation ANPDP — à valider juridiquement.
· ANPDP : déclaration ou autorisation ? Déclaration générale vs autorisation pour données de santé — texte exact à vérifier auprès de l'ANPDP.
· SQLite en production : acceptable pour 1-3 utilisateurs selon certaines sources, déconseillé dès qu'il y a plusieurs écrivains selon d'autres.
· « Données de santé obligatoirement en Algérie » : provient d'un README étudiant, pas du texte officiel.
· PWA = hors ligne : simplification ; le service worker exige HTTPS et la synchro doit être conçue explicitement.
· Sources commerciales (Symloop) : chiffres de coût/sécurité indicatifs et marketing.

Sources les plus fiables

1. Loi 18-07 / 25-11 & ANPDP (CMS Expert Guide) : https://cms.law/en/int/expert-guides/cms-expert-guide-to-data-protection-and-cyber-security-laws/algeria2
2. Django vs FastAPI (auth, admin, ORM) : https://www.stanza.dev/compare/django-vs-fastapi
3. SQLite vs PostgreSQL (concurrence, ops) : https://www.hivenet.com/post/sqlite-vs-postgresql
4. Offline-first & conflits (service worker, IndexedDB, file) : https://github.com/plurano/sveltesentio/blob/main/docs/compose/offline-first.md
5. django-pwa (HTTPS, manifeste, service worker) : https://github.com/silviolleite/django-pwa
6. Offline-first santé à distance (Zenodo) : https://zenodo.org/records/15486778
7. Hébergement Algérie/Europe & sauvegardes (Symloop — source commerciale, à recouper) : https://symloop.com/fr/blog/heberger-application-algerie-ou-europe-2027-ou-mettre-serveurs-et-donnees-latence-paiement-sauvegardes-reprise-montage-mixte/