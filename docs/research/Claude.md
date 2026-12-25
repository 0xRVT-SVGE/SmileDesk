Le MVP tient en **5 briques : connexion, patients, agenda, actes, paiements**. L’odontogramme graphique, le QR « DGI » et le hors-ligne en sortent.

## 1. Matrice

Sur 9 fiches. Les 2 fiches sécurité parlent peu du métier, et un score élevé montre un accord entre IA, pas un besoin prouvé.

| Fonctionnalité | Fiches | Complexité |
|---|---|---|
| Agenda / RDV | 7 | Moyenne |
| Dossier patient, alertes | 6 | Faible |
| Paiements, reste dû | 6 | Moyenne |
| Devis / factures | 6 | Moyenne |
| Actes et tarifs | 6 | Faible |
| Odontogramme | 6 | Élevée |
| Connexion et rôles | 6 | Faible à moyenne |
| Rappels | 6 | Faible (lien) / élevée (API) |
| Tableau de bord | 5 | Faible |
| Plans multi-séances | 5 | Moyenne à élevée |
| Sauvegardes | 5 | Faible |
| Journal d’audit | 4 | Moyenne |
| Hors-ligne / PWA | 4 | Très élevée |
| Radios, documents | 3 | Moyenne |
| Ordonnances PDF | 3 | Faible à moyenne |
| Urgences | 3 | Faible |
| Stock | 3 | Moyenne |
| Portail patient | 3 | Élevée |
| Arabe / RTL | 2 | Moyenne |
| QR DGI | 2 | Moyenne |
| Labo prothèses | 2 | Moyenne |

## 2. MoSCoW

**Must (le MVP)**

1. Connexion avec 2 rôles : dentiste et secrétaire.
2. Patients : recherche, fiche courte, allergies visibles.
3. Agenda : créer, déplacer et annuler un RDV, sans chevauchement (formulaire, pas de glisser-déposer).
4. Actes réalisés : catalogue avec tarifs, numéro de dent FDI en simple champ.
5. Paiements : acomptes, paiements partiels, reste dû.

**Should (seulement si le MVP marche à J5)**

- Reçu ou devis PDF.
- Grille cliquable des dents.
- Bouton WhatsApp avec message prérempli.

**Could**

- Tableau de bord, ordonnances, upload de radios, créneaux d’urgence.

**Won’t**

- QR DGI, SMS automatiques, hors-ligne, portail patient, arabe/RTL.
- Chifa/CNAS, stock, labo, IA, MFA, anonymisation automatique.

## 3. Contradictions et vérifications

**QR code DGI.** Kimi et Qwen le prévoient. Un éditeur de logiciel, Almawarid, affirme qu’il est obligatoire depuis 2023, mais un autre site commercial soutient qu’aucun QR code n’est exigé à ce jour. Je n’ai vu aucun texte officiel : demandez à un comptable, et ne l’écrivez pas comme obligation.

**Loi 25-11.** Le délai de notification d’une violation est bien de cinq jours au maximum (les 72 h sont à écarter), et un délégué à la protection des données est obligatoire. Cela pèsera sur un déploiement réel.

**Autres points**

| Sujet | Contradiction | Décision pour vous |
|---|---|---|
| Hébergement | « Interdiction stricte » (Qwen) ou transfert soumis à autorisation | Données fictives, y compris dans vos prompts IA |
| Conservation | 10 ou 20 ans, sans texte confirmé | Archiver, ne pas supprimer |
| Durée du projet | DeepSeek suppose 10 semaines | Ne pas reprendre son périmètre |
| Stack | Django + HTMX ou React | À trancher d’abord : la librairie d’odontogramme citée exige React |
| Absences | Chiffres divergents, aucun taux algérien établi selon Gemini | Aucun pourcentage dans le cahier des charges |
| Chifa, timbre | 70 ou 80 %, 5 ou 30 DA | Hors MVP ; timbre à vérifier avant tout reçu espèces |

**À demander à un dentiste ou une secrétaire :** la fréquence des paiements fractionnés, l’existence d’une assistante, et un exemple réel de reçu.