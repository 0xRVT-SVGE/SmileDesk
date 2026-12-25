Fiche synthèse — App web de gestion de cabinet dentaire (MVP 10 semaines)
Fiche synthèse — SmileDesk (MVP 7 jours)

Fonctionnalités MVP (5 max, 1 ligne chacune)

Solutions retenues

· Architecture : monolithe Django + HTMX + PWA légère (1 dépôt, 1 déploiement).
· Stack : Django 5 + SQLite (WAL) + templates Django + admin natif — auth, rôles, migrations et CRUD fournis gratuitement (mise en place ~0,5–1 jour).
· Architecture : monolithe Django rendu serveur (pas de SPA, pas d'API séparée).
· Modèle : 8 entités (Utilisateur, Patient, RendezVous, Acte, DossierClinique, Facture, Paiement, + Devis prévu mais sans UI), montants en Decimal(10,2).

Sources les plus fiables

1. Loi 18-07 / 25-11 & ANPDP (CMS Expert Guide) : https://cms.law/en/int/expert-guides/cms-expert-guide-to-data-protection-and-cyber-security-laws/algeria2
1. Django docs — auth, admin, permissions, migrations : https://docs.djangoproject.com/en/stable/topics/auth/ , https://docs.djangoproject.com/en/stable/ref/contrib/admin/ , https://docs.djangoproject.com/en/stable/topics/migrations/
2. Django docs — file uploads / MEDIA_ROOT : https://docs.djangoproject.com/en/stable/topics/http/file-uploads/
3. SQLite — WAL et concurrence : https://www.sqlite.org/wal.html , https://www.sqlite.org/atomiccommit.html
