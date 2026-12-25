FICHE SYNTHÉTIQUE — Sécurité & Conformité

Application Web de Gestion de Cabinet Dentaire | Projet Étudiant | Algérie


FONCTIONNALITÉS DE SÉCURITÉ (1 ligne chacune)

#	Fonctionnalité	Description	
1	Authentification forte	Mots de passe hashés (bcrypt/Argon2) + MFA en option.	
2	RBAC	3 rôles : Dentiste (tout accès), Assistant (lecture/édition limitée), Admin (tech only).	
3	Chiffrement	AES-256 au repos, TLS 1.3 en transit, clés stockées séparément.	
4	Journal d'audit	Log immuable de chaque accès/ modification de dossier patient.	
5	Gestion des sessions	Timeout 15 min, invalidation côté serveur, token JWT sécurisé.	
6	Sauvegardes chiffrées	Backup quotidien local + cloud algérien (si disponible).	
7	Consentement électronique	Formulaire signé numériquement avant tout traitement.	
8	Anonymisation	Suppression/ anonymisation automatique post-conservation.	
9	Filtrage OWASP	Protection injection SQL, XSS, CSRF, sécurisation des uploads.	
10	Tableau de bord conformité	Vue résumée des alertes sécurité et échéances légales.	

---

PROBLÈMES CLÉS

Problème	Impact	
Données de santé = sensibles → autorisation préalable ANPDP obligatoire	Blocage légal si ignoré	
DPO obligatoire depuis juillet 2025 (Loi 25-11)	Charge organisationnelle	
Hébergement local requis (transferts internationaux interdits sans autorisation)	Contrainte technique majeure	
Notification violation : 5 jours	Délai court, processus à préparer	
Sanctions : jusqu'à 5 ans prison + 1 000 000 DA	Risque pénal réel	
Durée conservation non codifiée (10 ans pratique courante, pas de texte)	Incertitude juridique	
Formulaires ANPDP : disponibilité incertaine en 2023, évoluée depuis	Confusion sur la procédure réelle	

---

SOLUTIONS RETENUES POUR LE MVP

Priorité	Solution  Justification	
Critique	Auth forte + HTTPS + chiffrement base	Base technique minimale, implémentation rapide	
Critique	RBAC + journal d'audit	Secret médical + traçabilité légale	
Critique	Sauvegardes + timeout sessions	Disponibilité + réduction surface d'attaque	
Important	Consentement patient documenté	Fondement légal du traitement	
Important	Hébergement local (ou simulation)	Préparation conformité transferts	
Différé	MFA, anonymisation auto, DPO formel, autorisation ANPDP	Nécessaires mais lourds pour MVP académique	

---

CONTRADICTIONS & POINTS NON VÉRIFIÉS

Point	Contradiction / Incertitude	
Délai notification	72h (Gide 2023) vs 5 jours (Loi 25-11) → la loi a évolué	
Formulaires ANPDP	Indisponibles en 2023 / portail opérationnel en 2026 → situation résolue ?	
RNSI 2020	Contraignant organismes publics / recommandé pour privé ?	
Durée conservation	10 ans "pratique courante" / aucun texte algérien confirmé	
DPO projet étudiant	"Tout organisme" (loi) / exemption académique implicite ?	

---

SOURCES LES PLUS FIABLES

Source	Fiabilité	Pourquoi	
Loi 18-07 JO + Loi 25-11 JO	⭐⭐⭐⭐⭐	Textes législatifs originaux, source primaire	
Portail ANPDP (espace-rt.anpdp.dz)	⭐⭐⭐⭐⭐	Autorité régulatrice, formulaires officiels	
RNSI 2020 (mpt.gov.dz)	⭐⭐⭐⭐☆	Référentiel technique national, mais cible publics	
Gide Loyrette Nouel (2023)	⭐⭐⭐⭐☆	Cabinet d'avocats international, mais date d'avant la Loi 25-11	
Le360.ma, Droit-Afrique.com	⭐⭐⭐☆☆	Synthèses accessibles, mais non officielles, parfois imprécises	
Sources françaises (HAS, CNIL)	⭐⭐☆☆☆	Bonnes pratiques techniques, non applicables juridiquement en Algérie	