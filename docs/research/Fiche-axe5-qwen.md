# FICHE SYNTHÉTIQUE — UX Cabinet Dentaire (MVP 1 semaine)

**Contexte** : App web, binôme étudiant + IA, Algérie, 1–3 dentistes + 1 secrétaire, utilisateurs non techniques, délai 7 jours.

---

## ⚙️ FONCTIONNALITÉS MVP (1 ligne chacune)

- **Recherche patient** : barre unique nom/téléphone avec auto-complétion instantanée.
- **Dashboard secrétaire** : prochains RDV du jour + bouton flottant « + Nouveau RDV ».
- **Agenda jour/semaine** : vue FullCalendar/SVAR, filtrage par dentiste (pastilles couleur).
- **Prise de RDV < 30s** : 4 interactions max (recherche → dentiste → créneau → confirmer).
- **Gestion retards** : ligne orange automatique si > 15 min de retard.
- **Insertion urgence** : modale proposant le prochain trou libre de 15/30 min.
- **Dossier dentiste (tablette)** : schéma dentaire cliquable + 3–4 actes fréquents.
- **Saisie d'acte** : clic dent → menu contextuel → validation en 2 étapes.
- **Caisse simplifiée** : total jour + 2 boutons (Espèces / CIB-Edahabia).
- **Toggle FR/AR (RTL)** : bascule globale via `dir="rtl"` + libellés statiques traduits.
- **Navigation adaptative** : sidebar PC, bottom-nav tablette/mobile.

---

## 🚨 PROBLÈMES CLÉS IDENTIFIÉS

1. **Surcharge de champs** à la création patient (frein secrétaire).
2. **Jargon médical** incompris par la secrétaire.
3. **Absence de feedback** après validation (doute, double-clic).
4. **Cibles tactiles trop petites** (< 44px) → inutilisables sur tablette.
5. **Navigation profonde** (> 2 clics vers l'agenda).
6. **RTL mal géré** : marges CSS non logiques, icônes non miroitées.
7. **Tentation du scope creep** : statistiques, SMS, PDF → impossibles en 7 jours.

---

## ✅ SOLUTIONS RETENUES

| Problème | Solution MVP |
|---|---|
| Création patient | 3 champs uniquement : nom, prénom, téléphone |
| Jargon | Libellés grand public (« Soin racine », « Détartrage ») |
| Feedback | Toast vert + son discret + désactivation bouton après clic |
| Tactile | Zones min 48px, boutons d'action pleins écrans |
| Navigation | Agenda = page d'accueil par défaut |
| RTL | `margin-inline-start` (Tailwind `ms-*`) + icônes SVG symétriques |
| Scope | Règle : si ça ne sert pas à *RDV / voir patient / encaisser* → coupé |

---

## ⚖️ CONTRADICTIONS & ARBITRAGES

- **Bilinguisme complet vs 1 semaine** → abandon de la traduction dynamique ; toggle manuel sur libellés statiques uniquement.
- **Schéma dentaire complet (32 dents + pathologies) vs rapidité** → schéma simplifié, 4 actes max par dent.
- **Rappels SMS patients vs coût API / délai** → reporté post-MVP ; remplacé par affichage écran (secrétaire appelle).
- **Agenda multi-dentistes complexe vs 1 semaine** → pastilles couleur + filtre unique, pas de vue « ressource » avancée.
- **PDF ordonnance vs réalité** → remplacé par affichage écran photo-friendly.

---

## 📚 SOURCES LES PLUS FIABLES

- **Agenda** : [FullCalendar](https://fullcalendar.io/) (MIT, le standard) et [SVAR Calendar](https://svar.dev/blog/svar-calendar-for-react-svelte-vue/) (open-source, mai 2026).
- **UI RTL** : [Flowbite](https://flowbite.com/) (composants Tailwind RTL-ready) + documentation Tailwind sur les marges logiques.
- **Typographie arabe** : [Google Fonts — Cairo](https://fonts.google.com/specimen/Cairo) et [Noto Sans Arabic](https://fonts.google.com/noto/specimen/Noto+Sans+Arabic) (OFL, lisibles écran).
- **UX santé** : *Common UX Mistakes in Healthcare Software* (eseospace.com, déc. 2025) + *7 Healthcare Software UX Mistakes* (develenza.com, nov. 2026) — alerte fatigue, formulaires redondants, jargon.
- **Accessibilité tactile** : normes WCAG 2.2 — cibles min 44×44 px (48 px recommandé mobile).

---

**🎯 Règle d'or de la semaine** : *Si une fonction ne tient pas dans le flux RDV → Dossier → Caisse, elle n'existe pas.*