# Fiche : conformité et sécurité d'une application de cabinet dentaire (Algérie)

## Fonctionnalités de sécurité (MVP)
- Hachage des mots de passe (Argon2 ou bcrypt) avec une politique de mot de passe.
- Rôles et moindre privilège (dentiste, assistant, admin).
- HTTPS/TLS partout.
- Chiffrement de la base de données et des sauvegardes.
- Journal d'audit : qui a consulté ou modifié quel dossier.
- Sessions sécurisées : expiration, cookies HttpOnly/Secure, déconnexion automatique.
- Protections OWASP : requêtes paramétrées, CSRF, validation, contrôle d'accès côté serveur.
- Sauvegardes quotidiennes avec test de restauration.
- Information et consentement du patient.
- Plus tard : 2FA, chiffrement par champ, rétention automatisée, test d'intrusion, procédure d'incident.

## Problèmes clés
- Fuite de dossiers (gravité 5).
- Perte de données (gravité 5).
- Accès non autorisé (gravité 4).
- Transfert ou hébergement à l'étranger sans autorisation (gravité 4).
- Absence de base légale : consentement ou autorisation ANPDP (gravité 4).
- Failles OWASP (gravité 4).

## Solutions retenues
- Données fictives uniquement pendant la phase étudiante.
- Hébergement en Algérie, pour éviter la question du transfert (art. 44).
- Rôles (RBAC), chiffrement et sauvegardes automatiques.
- Dossier de demande ANPDP préparé avec le cabinet.
- Contrat avec le cabinet sur les rôles et la confidentialité.

## Contradictions et points non vérifiés
- Aucune durée officielle de conservation trouvée. La loi 18-11 renvoie à un texte réglementaire. Les 20 ans viennent d'un mémoire universitaire.
- Le choix entre déclaration et autorisation n'est pas confirmé. L'autorisation est probable, car les données sont sensibles.
- Un hébergement local obligatoire n'est pas confirmé par un texte que j'ai lu.
- Le rôle du cabinet et le vôtre (responsable du traitement ou sous-traitant) restent à confirmer.
- OWASP et les pratiques de chiffrement sont des standards internationaux. Ils ne sont pas des obligations algériennes explicites.

## Sources les plus fiables
- Loi 18-07 (données sensibles art. 18, transfert art. 44, sanctions art. 67) : [Journal officiel n° 34](https://joradp.dz/FTP/JO-FRANCAIS/2018/F2018034.pdf) et [ministère de la Justice](https://droit.mjustice.gov.dz/sites/default/files/loi_fr_18-07.pdf).
- Autorité de contrôle et guides : [anpdp.dz](https://anpdp.dz/ar/storage/2025/05/%D9%82%D8%A7%D9%86%D9%88%D9%86-18-07.pdf).
- Secret médical et dossier du dentiste : [code de déontologie](https://services.mesrs.dz/EthiqueDeontologie/DocumentsCharte/2-FR.pdf).
- Dossier médical et archivage (art. 445) : [loi 18-11 sur la santé](https://www.joradp.dz/FTP/jo-francais/2018/F2018046.pdf).

Cette fiche ne remplace pas l'avis d'un juriste ou de l'ANPDP.

