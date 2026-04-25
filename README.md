# POC Extraction PDF

Pipeline déterministe d'extraction documentaire PDF avec interface web et authentification SQLite.

## Lancement rapide

```bash
# 1. Copier la config
cp .env.example .env

# 2. Installer les dépendances
pip install -r requirements.txt

# 3. Lancer
python run.py
```

Accès : http://localhost:5000
Login par défaut : **admin** / **admin1234**

## Docker

```bash
docker-compose up --build
```

## Structure

```
extractor_pdf/
├── app/
│   ├── __init__.py          # App factory Flask
│   ├── auth.py              # User model (SQLite + Flask-Login)
│   ├── database.py          # Init DB + connexion
│   ├── routes.py            # Blueprints auth + main
│   ├── modules/
│   │   └── extractor.py     # Pipeline PDF (texte, OCR, tables, champs)
│   └── templates/
│       ├── base.html
│       ├── login.html
│       ├── dashboard.html
│       └── result.html
├── tests/
│   ├── test_auth.py
│   └── test_extractor.py
├── run.py
├── requirements.txt
├── Dockerfile
└── docker-compose.yml
```

## Tests

```bash
pytest tests/ -v
```
