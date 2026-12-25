**FICHE SYNTHÉTIQUE : PROJET GESTION CABINET DENTAIRE (ALGÉRIE)**  
*Délai : 1 semaine | Équipe : 2 étudiants | Cible : 1 à 3 dentistes + 1 secrétaire*

---

### 🛠️ Fonctionnalités du MVP (1 ligne chacune)
- **Odontogramme interactif** : Saisie visuelle de l’état dentaire via une librairie open-source existante (ex: `react-advanced-odontogram`).
- **Calendrier de RDV simple** : Création, modification et annulation de créneaux par la secrétaire ou le dentiste, sans synchronisation temps réel complexe.
- **Facturation et export PDF** : Génération automatique de factures incluant un QR code conforme aux exigences de la DGI algérienne.
- **Tableau de bord minimal** : Affichage instantané du chiffre d’affaires du mois, du nombre total de patients et des RDV du jour.
- **Sauvegarde et restauration** : Export et import manuel de la base de données (fichier `.sql`) pour garantir la sécurité des données sans infrastructure cloud.

---

### ⚠️ Problèmes Clés
1. **Délai extrême (1 semaine)** : Incompatible avec le développement de fonctionnalités avancées (prise de RDV en ligne, IA générative, gestion de stock temps réel).
2. **Contrainte légale absolue (Loi 18-07)** : Interdiction stricte du transfert de données de santé hors du territoire algérien, excluant les SaaS étrangers et les API LLM (OpenAI, etc.).
3. **Réalité économique locale** : Taux d’absentéisme élevé (18-22%) et système de remboursement CNAS obsolète (NGAP 1987), rendant le suivi des impayés et des mutuelles critique mais complexe à modéliser.

---

### ✅ Solutions Retenues pour le MVP
- **Architecture** : Application web auto-hébergée (serveur local dans le cabinet ou VPS hébergé en Algérie) pour garantir la souveraineté des données.
- **Stack technique** : Frontend React (avec composants UI préfabriqués) + Backend léger (Node.js/Express ou Python/FastAPI) + Base de données relationnelle (SQLite pour la simplicité ou PostgreSQL).
- **Communication** : Rappels par email (via SMTP gratuit) plutôt que SMS/WhatsApp pour éviter les coûts variables, les blocages techniques et les risques légaux liés au consentement.
- **IA** : Abandon total des LLM cloud. Remplacement par des outils locaux et sûrs si nécessaire (ex: OCR via `Tesseract.js` pour la numérisation de documents), ou aucune IA pour ce MVP.

---

### ⚖️ Contradictions et Points de Vigilance
- **Rappels automatiques vs Loi 18-07** : La haute valeur des rappels (SMS/email) s’oppose à l’exigence légale de consentement explicite préalable, ce qui alourdit l’UX et le développement pour un MVP d’une semaine.
- **Ambition IA vs Souveraineté des données** : L’idée d’un "assistant IA pour résumer les dossiers" est techniquement facile mais juridiquement catastrophique (transfert de données sensibles vers des serveurs étrangers = sanctions pénales).
- **Gestion des acomptes** : La règle métier (acompte non remboursable en cas d’annulation par le patient) doit être clairement tracée dans le code, ce qui ajoute une complexité logique à un module de facturation censé être simple.

---

### 📚 Sources les Plus Fiables
1. **Loi n° 18-07** (JORADP) relative à la protection des données personnelles : Cadre légal absolu pour l’hébergement local, le consentement et les sanctions (amendes jusqu’à 10M DZD).
2. **Nomenclature Générale des Actes Professionnels (NGAP) & Textes CNAS/CASNOS** : Réalité économique des remboursements (valeur du point gelée à 10,50 DZD) et prédominance des actes "hors nomenclature".
3. **Documentation technique open-source** (ex: `react-advanced-odontogram`, `jsPDF`) : Preuve de faisabilité technique pour intégrer des fonctionnalités à haute valeur en quelques heures.
4. **Études sectorielles sur l’absentéisme en santé** : Données chiffrées validant la réduction de 35% à 50% des "no-shows" grâce aux rappels, justifiant l’effort de développement sur ce point.