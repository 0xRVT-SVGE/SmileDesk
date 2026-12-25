
CONTEXTE
Application web de gestion pour cabinet dentaire (1-3 dentistes + 1 secrétaire), projet étudiant en binôme, Algérie.

---

FONCTIONNALITÉS ESSENTIELLES

#	Fonctionnalité	Description en 1 ligne	
1	Agenda multi-praticien	Planification visuelle des RDV pour 1-3 dentistes avec glisser-déposer.	
2	Fiche patient numérique	Dossier centralisé : coordonnées, historique médical, antécédents, allergies.	
3	Odontogramme interactif	Représentation graphique des 32 dents avec états (sain, carié, traité, manquant).	
4	Gestion des actes/cotations	Catalogue d'actes dentaires avec tarifs personnalisables par cabinet.	
5	Devis et facturation DGI	Génération de devis détaillés et factures avec QR code conforme DGI algérienne.	
6	Suivi des paiements	Tracabilité des encaissements en espèces, acomptes, échéanciers, restes dus.	
7	Séances multi-visites	Chaînage des rendez-vous pour un même traitement (ortho, prothèse, endo).	
8	Rappels automatiques	SMS/WhatsApp de confirmation et rappel 24-48h avant le RDV.	
9	Tableau de bord	Vue synthétique : RDV du jour, impayés, patients en attente, chiffre d'affaires.	
10	Gestion des urgences	Créneaux réservés et fiche de tri rapide pour les appels urgents.	

---

PROBLÈMES CLÉS

Problème	Impact	Priorité	
RDV manqués	Perte de revenus directe, temps perdu	🔴 Haute	
Impayés / paiements fractionnés mal tracés	Trou de trésorerie, conflits patients	🔴 Haute	
Dossiers papier désorganisés	Perte d'informations, lenteur d'accès	🔴 Haute	
Facturation non conforme DGI	Risque fiscal, amendes possibles	🔴 Haute	
Urgences désorganisant l'agenda	Retards en chaîne, stress équipe	🟡 Moyenne	
Mélange argent personnel/professionnel	Comptabilité opaque, litiges	🟡 Moyenne	
Perte de temps téléphonique	Surcharge de la secrétaire	🟢 À traiter	

---

SOLUTIONS RETENUES

Pour	Solution	Avantage principal	Inconvénient	
RDV manqués	Rappels SMS/WhatsApp automatiques	-30% de no-shows	Coût SMS, dépendance réseau	
Impayés	Échéancier formalisé + acompte obligatoire	Trésorerie sécurisée	Résistance culturelle	
Dossiers papier	Dossier patient 100% numérique	Accès instantané, sauvegarde	Investissement initial	
Conformité DGI	Facturation intégrée QR code	Légalité assurée	Mise à jour réglementaire	
Urgences	Plages bloquées + tri téléphonique guidé	Agenda préservé	Réduction capacité programmée	
Surcharge secrétaire	Portail patient (RDV, documents)	Autonomie patient	Adoption progressive	

---

CONTRADICTIONS & POINTS NON VÉRIFIÉS

Point	Statut	Risque pour le projet	
Taux de remboursement CNAS/CASNOS des soins dentaires	❓ Non vérifié	Impossible de simuler le reste à charge patient	
Existence d'API CNAS/CASNOS pour intégration directe	❓ Non vérifié	Fonctionnalité "tiers payant" peut être irréalisable	
Obligation légale de l'assistant dentaire	❓ Non vérifié	Rôle de l'assistant peut être surestimé dans l'architecture	
Pourcentage réel de paiement en espèces	⚠️ Partiellement sourcé	Sous-estimation possible des paiements par carte	
Durée de conservation légale des dossiers	❓ Non vérifié (20 ans au Maroc)	Archivage potentiellement non conforme	

---

SOURCES LES PLUS FIABLES

Rang	Source	Fiabilité	Utilisation	
1	CNAS.dz (site officiel)	⭐⭐⭐⭐⭐	Structure de la sécurité sociale, services en ligne	
2	Modèle de facture dentaire Algérie (Scribd)	⭐⭐⭐⭐⭐	Preuve du paiement en espèces, format documentaire réel	
3	Almawarid.dz (éditeur logiciel algérien)	⭐⭐⭐⭐☆	Erreurs administratives courantes, contexte local	
4	Dentisapp / SmileyTooth (sites officiels)	⭐⭐⭐⭐☆	Benchmark fonctionnalités, prix du marché local	
5	HAS France (dossier patient odontologie)	⭐⭐⭐⭐☆	Référentiel qualité dossier patient (adaptable)	
6	Santé Tropicale (revue spécialisée)	⭐⭐⭐⭐☆	Revendications sectorielles, niveau de remboursement	
7	L'Information Dentaire (presse pro)	⭐⭐⭐☆☆	Bonnes pratiques internationales (à vérifier localement)	

> ⚠️ Attention : Les sources françaises (HAS, L'Information Dentaire) décrivent des cadres réglementaires différents. À utiliser comme inspiration, pas comme norme algérienne.

---

RECOMMANDATION IMMÉDIATE

Valider en interview les 5 questions de la recherche auprès d'au moins 2 dentistes et 1 secrétaire algériens avant de figer l'architecture technique, notamment :
- Processus réel de la carte Chifa
- Fréquence des paiements fractionnés
- Existence ou non de l'assistant dans les petits cabinets