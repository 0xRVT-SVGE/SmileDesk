# SmileDesk : règles pour les agents IA

## Contexte à lire
- `docs/STATUS.md`, puis seulement les fichiers utiles à la tâche.
- `docs/ARCHITECTURE.md` pour les modèles, les URL et les droits.
- Ne pas lire `docs/research/` sans demande : ce ne sont pas des spécifications.

## Stack
Django 5.2 LTS, templates Django, Bootstrap 5 (fichiers locaux), PostgreSQL.
Dépendances autorisées : `django`, `psycopg[binary]`, `python-dotenv`.

## Commandes de vérification
    python manage.py check
    python manage.py makemigrations --check --dry-run
    python manage.py test

## Règles
- Donner d'abord le plan (fichiers, migrations). Coder seulement après « GO ».
- Un module à la fois, changements minimaux.
- Droits vérifiés dans la vue ou le formulaire, jamais seulement dans le template.
- Logique métier dans `services.py`, saisies dans `forms.py`, vues courtes.
- Argent : `DecimalField(max_digits=10, decimal_places=2)`, jamais `float`.
- Aucune suppression d'acte, de paiement ou de patient.

## Interdit sans accord explicite
- Ajouter une dépendance.
- Modifier un modèle d'une autre app ou une migration déjà fusionnée.
- Utiliser `csrf_exempt`, `|safe`, du SQL brut avec des saisies.
- Lire ou afficher `.env`, utiliser des données réelles de patients.
