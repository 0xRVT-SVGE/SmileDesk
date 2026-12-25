Fiche synthèse — App web de gestion de cabinet dentaire (MVP 10 semaines)
Fiche synthèse — SmileDesk (MVP 7 jours)

Fonctionnalités MVP (5 max, 1 ligne chacune)

1. Auth + rôles : connexion Django, groupes Dentiste / Secretaire / Admin, permissions par vue.
2. Patients : CRUD fiche patient (identité, téléphone, notes).
3. Rendez-vous : création/consultation par dentiste et patient, statut simple.
4. Dossier / actes simple : un dossier clinique par patient, actes réalisés liés au catalogue Acte.
5. Facture simple : facture liée au patient, paiements en DecimalField, pas de devis multi-lignes.

Plus tard : devis, rappels SMS, statistiques, API mobile, multi-cabinets, HTMX/SPA.

Problèmes clés

Problème Gravité
Périmètre qui déborde (ajout devis/stats/API en semaine 1) 5
Choix FastAPI/SPA → auth, admin, migrations à assembler 5
Fichiers dans MEDIA_ROOT sans sauvegarde 4
Vues non protégées par @permission_required 4
PWA offline (IndexedDB + Background Sync) à écrire/déboguer 4
SQLite + écritures concurrentes (SQLITE_BUSY) 3
Render free : endormissement 15 min + cold start 30–60 s 3
Pas de chiffrement au repos sur SQLite 3

Solutions retenues

· Architecture : monolithe Django + HTMX + PWA légère (1 dépôt, 1 déploiement).
· Stack : Django 5 + SQLite (WAL) + templates Django + admin natif — auth, rôles, migrations et CRUD fournis gratuitement (mise en place ~0,5–1 jour).
· Architecture : monolithe Django rendu serveur (pas de SPA, pas d'API séparée).
· Modèle : 8 entités (Utilisateur, Patient, RendezVous, Acte, DossierClinique, Facture, Paiement, + Devis prévu mais sans UI), montants en Decimal(10,2).
· Auth : auth.User + Profil.role + Group/Permission + @permission_required sur chaque vue.
· Fichiers : FileField + MEDIA_ROOT local + sauvegarde USB quotidienne de db.sqlite3 et MEDIA_ROOT.
· Déploiement : local LAN (runserver 0.0.0.0:8000) en priorité ; Render free si URL publique exigée (accepter cold start + base PostgreSQL gratuite qui expire à 30 j).
· Coupures : PWA + file IndexedDB + Background Sync sur 2 formulaires seulement (rendez-vous, paiement) ; fallback bouton « Réessayer » sur Safari/iOS.

Contradictions / points non vérifiés

· « Django trop lourd » vs « Django = MVP le plus rapide » : lourd en fonctionnalités non utilisées, mais avantage décisif dès qu'il faut auth+rôles+admin en 7 jours. Point non vérifié : temps réel de familiarisation des 2 étudiants avec Django (0,5 j → 1,5–2 j s'ils partent de zéro).
· SQLite « tient après coupure de courant » vs « un seul écrivain » : vrai sur la durabilité ACID, limitant sur la concurrence en écriture. Profil de charge réel du cabinet non mesuré.
· Render « gratuit permanent » vs PostgreSQL free qui expire à 30 j : le compute reste gratuit, la base non. Point non vérifié : si le projet doit rester en ligne > 1 mois.
· PWA offline « partout » vs Background Sync non supporté sur Safari/iOS : parc de navigateurs du cabinet non connu.
· « 1 semaine » vs « Django Time-to-MVP 1–2 semaines » : le délai de 7 jours n'est tenable que si le périmètre reste strictement à 5 fonctionnalités et sans personnalisation lourde de AUTH_USER_MODEL.

Sources les plus fiables

1. Loi 18-07 / 25-11 & ANPDP (CMS Expert Guide) : https://cms.law/en/int/expert-guides/cms-expert-guide-to-data-protection-and-cyber-security-laws/algeria2
1. Django docs — auth, admin, permissions, migrations : https://docs.djangoproject.com/en/stable/topics/auth/ , https://docs.djangoproject.com/en/stable/ref/contrib/admin/ , https://docs.djangoproject.com/en/stable/topics/migrations/
2. Django docs — file uploads / MEDIA_ROOT : https://docs.djangoproject.com/en/stable/topics/http/file-uploads/
3. SQLite — WAL et concurrence : https://www.sqlite.org/wal.html , https://www.sqlite.org/atomiccommit.html
4. Render free tier (limites, endormissement, PostgreSQL 30 j) : https://render.com/docs/free
5. PythonAnywhere free tier (whitelist, disque, ASGI) : https://help.pythonanywhere.com/pages/FreeAccountLimits/
6. MDN — PWA, Service Worker, IndexedDB, Background Sync : https://developer.mozilla.org/en-US/docs/Web/Progressive_web_apps , https://developer.mozilla.org/en-US/docs/Web/API/IndexedDB_API , https://developer.mozilla.org/en-US/docs/Web/API/Background_Synchronization_API

Les URL ci-dessus sont les sources primaires à citer ; les numéros de ligne du rapport initial renvoient aux mêmes documents.