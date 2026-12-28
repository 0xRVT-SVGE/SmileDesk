# SmileDesk : MoSCoW (validé le 26/12)

> Document historique : les points « à trancher » sont réglés. La référence est `docs/PROJECT.md` et `docs/DECISIONS.md`.

Je retiens **5 Must : connexion avec rôles, patients, agenda, actes réalisés, paiements avec reste dû**. C'est proche de ton hypothèse, mais la « facture » devient un suivi des paiements.

**Base de l'analyse :** 9 fiches, sans `Claude.md`. Comme Gemini, Kimi, Perplexity et Qwen en ont fourni deux chacun, j'indique aussi le nombre d'IA différentes. Ces chiffres mesurent un accord entre IA, pas un besoin vérifié auprès d'un cabinet.

## 1. Matrice des fonctionnalités

M = Must, S = Should, C = Could, W = Won't

| Fonctionnalité | Fiches /9 | IA /5 | Complexité | Classe |
|---|---|---|---|---|
| Agenda / RDV | 7 | 5 | Moyenne | **M** |
| Paiements, reste dû | 7 | 5 | Moyenne | **M** |
| Dossier patient, alertes | 6 | 5 | Faible | **M** |
| Actes et tarifs | 6 | 5 | Faible | **M** |
| Connexion et rôles | 6 | 4 | Faible (avec un framework complet) | **M** |
| Devis, factures, reçus | 6 | 5 | Moyenne | S (reçu seul) |
| Sauvegardes | 6 | 5 | Faible | Socle |
| Odontogramme | 6 | 4 | Élevée | W |
| Rappels | 6 | 4 | Faible (lien) à élevée (auto) | S (lien) |
| Tableau de bord | 5 | 4 | Faible | C |
| Plans multi-séances | 5 | 4 | Élevée | W |
| Portail patient, RDV en ligne | 5 | 5 | Élevée | W |
| Journal d'audit | 4 | 4 | Moyenne | S |
| Consentement patient | 4 | 4 | Faible (case et date) | Inclus dans Patients |
| Ordonnances PDF | 4 | 3 | Moyenne | C |
| Hors-ligne / PWA | 4 | 3 | Élevée | W |
| Stock | 4 | 3 | Moyenne | W |
| HTTPS, chiffrement | 3 | 3 | Faible à moyenne | Socle |
| Radios, documents | 3 | 3 | Moyenne | C |
| Urgences | 3 | 3 | Faible | C |
| IA | 3 | 3 | Élevée | W |
| CNAS / Chifa | 3 | 3 | Élevée | W |
| Arabe / RTL | 2 | 2 | Moyenne | W |
| QR code DGI | 2 | 2 | Moyenne, règles inconnues | W |
| Labo / prothèses | 2 | 1 | Moyenne | W |
| MFA, anonymisation auto | 2 | 2 | Moyenne à élevée | W |
| Multi-sites | 2 | 2 | Élevée | W |
| Salle d'attente en temps réel | 1 | 1 | Élevée | W |

## 2. Classement MoSCoW

### Must (le MVP)

| # | Module | Contenu minimal | Hors du module |
|---|---|---|---|
| 1 | Connexion et rôles | Dentiste et secrétaire, droits vérifiés côté serveur, admin = compte technique | 2FA, gestion fine des droits |
| 2 | Patients | Nom, prénom, téléphone obligatoires ; allergies et antécédents visibles ; consentement daté ; recherche | Pièces jointes |
| 3 | Rendez-vous | Créer, modifier, annuler, statut, liste jour/semaine, pas de chevauchement | Glisser-déposer, temps réel |
| 4 | Actes réalisés | Catalogue avec tarifs ; acte daté avec praticien, note et numéro de dent FDI en simple champ | Schéma dentaire |
| 5 | Paiements | Acomptes, paiements partiels, reste dû, annulation tracée sans suppression | Facture légale, échéancier, CNAS |

Pour le module 5, je propose **reste dû = somme des actes − somme des paiements valides**, avec le prix figé sur chaque acte réalisé. Cela évite les tables `Facture` et `LigneFacture` cette semaine. La contrepartie : pas de facture numérotée.

### Should (seulement si les 5 Must marchent à la fin de J5), dans cet ordre
1. Journal d'audit minimal (qui a modifié quoi), utile aussi pour ton orientation cybersécurité.
2. Reçu PDF, marqué comme non fiscal.
3. Bouton WhatsApp avec message prérempli.

### Could
Total encaissé du jour, créneaux d'urgence, ordonnances PDF, envoi de radios.

### Won't (cette semaine)
Tout ce qui est marqué W dans la matrice.

### Socle obligatoire (ce ne sont pas des fonctionnalités en plus)
- Mots de passe hachés, validation des entrées, protection CSRF, secrets dans `.env`.
- **Données fictives uniquement**, y compris dans les prompts envoyés aux IA.
- Un script de sauvegarde et **une restauration réellement testée**.
- HTTPS dès que l'application circule sur un réseau.

## 3. Contradictions entre les fiches

| Sujet | Divergence | Décision proposée / à vérifier |
|---|---|---|
| Odontogramme | « Plus tard » (Gemini, axe 1), dans le MVP ou central ailleurs | Exclu ; vérifier que ton professeur ne l'exige pas |
| Rappels | Automatiques, lien WhatsApp, e-mail ou simple appel | Lien seulement, avec accord du patient |
| Absences | -30 % ou -35 à -50 % annoncés, alors que Gemini ne trouve aucun taux algérien vérifié | Aucun pourcentage dans le cahier des charges |
| Hors-ligne | PWA avec synchronisation (Gemini) ou exclu (DeepSeek) | Exclu ; conserver le formulaire en cas d'erreur |
| Hébergement | « Interdiction stricte » à l'étranger (Qwen) ou transfert soumis à autorisation | Données fictives maintenant ; avis juridique avant tout usage réel |
| Formalité ANPDP | Autorisation obligatoire (Kimi), seulement probable (Perplexity) | À confirmer auprès de l'ANPDP |
| Fiche patient | 3 champs (Qwen) ou antécédents complets | 3 obligatoires, le reste facultatif |
| Conservation | 10 ou 20 ans, sans texte confirmé | Archiver, ne rien supprimer |
| Timbre et CNAS | 5 ou 30 DA ; 70 ou 80 % | Hors MVP |
| Stack | Django ou React ; PostgreSQL ou SQLite | Étape 2 |

**Deux points vérifiés en ligne :**
- **Loi 25-11.** Elle impose un délégué à la protection des données, des registres et journaux de traitement, et la notification d'une violation sous cinq jours au plus. Les 72 h sont donc à écarter. Cela compte surtout pour un déploiement réel.
- **QR code DGI.** Kimi et Qwen le présentent comme une exigence. Ma recherche rapide n'a trouvé aucun texte officiel, et une source spécialisée indiquait en janvier 2026 que la facturation électronique n'avait pas de date d'entrée en vigueur. Ne l'écris pas comme une obligation sans avis d'un comptable.

## 4. Recommandations critiques

- **L'odontogramme est le principal sacrifice.** Il est très cité, mais c'est une interface complexe, et la librairie proposée impose React avant même le choix de la stack.
- **Les 5 Must sont déjà serrés.** L'agenda et les droits d'accès sont les endroits où je prévois le plus de bugs.
- **Définissez ensemble les modèles à J2.** Ton binôme a besoin de `Patient` pour l'agenda, et tes paiements dépendent des actes.
- **Critère de réussite :** la secrétaire crée un patient et un RDV, le dentiste saisit un acte, la secrétaire encaisse un acompte, et le reste dû est juste.

**À trancher avec ton binôme :** je propose que la secrétaire voie les allergies, les RDV et les montants, mais pas les notes cliniques. Je propose aussi que tous les dentistes du cabinet voient tous les patients (DeepSeek limite chacun aux siens), pour permettre les remplacements.