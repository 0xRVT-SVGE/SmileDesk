Fiche synthèse — Gestion de cabinet dentaire (Projet binôme, Algérie)
Problèmes clés
 * Saisie éparpillée (RDV, actes, paiements) et pertes de contexte clinique (allergies, historique par dent, radios).
 * No-shows récurrents et suivi fragile des paiements échelonnés / restes à charge.
 * Coûts SaaS étrangers inadaptés au marché algérien, dépendance réseau et règles d'assurance US/UE peu pertinentes.
Solutions retenues
 * Web + résilience hors ligne : PWA/API avec file de synchronisation et contrôle de concurrence pour encaisser les micro-coupures.
 * Cœur métier FDI : odontogramme FDI lié aux plans de traitement, devis, actes et soldes.
 * Imagerie & relances pragmatiques : import manuel de radios (DICOM/PNG/PDF) et rappels semi-automatisés (SMS/WhatsApp) avant toute automatisation lourde.
Fonctionnalités (1 ligne chacune)
 * Auth & RBAC : accès distincts praticien, assistante et admin avec journalisation de base.
 * Dossier patient : identité, alertes médicales, antécédents, consentements et pièces jointes.
 * Agenda multi-fauteuils : créneaux par praticien/fauteuil, statuts de RDV et liste d'attente.
 * Odontogramme FDI : schéma interactif par dent/face relié à l'historique clinique.
 * Devis & facturation : chiffrage d'actes, encaissements partiels, reçus et calcul du solde.
 * Ordonnances PDF : génération rapide à partir de modèles et posologies récurrentes.
 * Stock & péremption (plus tard) : suivi des consommables, lots et seuils d'alerte.
 * Labo / prothèses (plus tard) : fiches navettes, statuts d'essayage et délais de retour.
 * Rappels & portail (plus tard) : automatisation SMS/WhatsApp et confirmation patient.
 * Pilotage & IA (plus tard) : tableaux de bord CA/absences ; IA RX/vocale hors périmètre MVP.
Contradictions / points à vérifier
 * Statut d'Open Dental : confusion entre historique « open source » et évolution propriétaire récente ; schémas/dépôts publics non prêts pour l'usage local.
 * Tarifs & adoption : plusieurs éditeurs (Carestream, SmileyTooth, Dentisto) restent sur devis, sans donnée indépendante de parts de marché en Algérie.
Sources les plus fiables
 * Éditeurs & références : opendental.com, info.doctolib.fr, dentisapp.com, smileytoothlab.com, dentisto.ma.
 * Retours utilisateurs : capterra.com, softwareadvice.com, techradar.com.
 * Code / composants : github.com/clawnify/OpenDentist, github.com/ZoliQua/React-Advanced-Odontogram.