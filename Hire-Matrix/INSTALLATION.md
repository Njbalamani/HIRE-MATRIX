# Installation

HireMatrix runs natively on Python 3.12. Docker is optional; nothing in this guide requires it.

## 1. Prerequisites

- Python 3.12 with `pip`
- Git (optional, for cloning)
- Redis only if you want real Celery tasks
- PostgreSQL only if you want to use `DATABASE_URL`

## 2. Create a virtual environment

**Windows (PowerShell)**

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
Copy-Item .env.example .env
```

**macOS / Linux**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
cp .env.example .env
```

If PowerShell blocks activation, run `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` first.

## 3. Configure the environment

Generate a key and place it in `DJANGO_SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
```

`.env.example` contains placeholders only. Replace them with local values; never commit `.env`. Django reads `os.getenv` directly and does **not** load `.env` on its own.

**Windows (PowerShell)**

```powershell
$env:DJANGO_SECRET_KEY = python -c "import secrets; print(secrets.token_urlsafe(64))"
$env:DJANGO_DEBUG = "1"
$env:ENVIRONMENT = "development"
$env:ALLOWED_HOSTS = "localhost,127.0.0.1,testserver"
```

**macOS / Linux**

```bash
export DJANGO_SECRET_KEY="$(python -c 'import secrets; print(secrets.token_urlsafe(64))')"
export DJANGO_DEBUG="1"
export ENVIRONMENT="development"
export ALLOWED_HOSTS="localhost,127.0.0.1,testserver"
```

Production startup rejects placeholder or short secret keys, `DJANGO_DEBUG=1`, and wildcard `ALLOWED_HOSTS`.

For a POSIX shell you can export all values from the file:

```bash
set -a
. ./.env
set +a
```

Available settings include `DJANGO_SECRET_KEY`, `DJANGO_DEBUG`, `ENVIRONMENT`, `ALLOWED_HOSTS`, `DATABASE_URL`, `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `CELERY_TASK_ALWAYS_EAGER`, the `EMAIL_*` variables, `DEFAULT_FROM_EMAIL`, `ENABLE_EXTERNAL_AI`, `EXTERNAL_AI_ENDPOINT`, `EXTERNAL_AI_KEY`, `SECURE_HSTS_SECONDS`, and the Compose-only `POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`. `whitenoise` and `django-environ` are not used.

## 4. Database

With no `DATABASE_URL`, Django uses `db.sqlite3` in the project root, which is sufficient for development and tests. Initial migrations are checked in, so apply them directly:

```bash
python manage.py migrate --noinput
```

To use PostgreSQL, create a database and role, then export a URL. `psycopg2-binary` is installed by `requirements.txt`.

```powershell
$env:DATABASE_URL = "postgresql://USER:PASSWORD@HOST:5432/DB_NAME"
```

```bash
export DATABASE_URL="postgresql://USER:PASSWORD@HOST:5432/DB_NAME"
```

Then apply migrations to the PostgreSQL database:

```bash
python manage.py migrate --noinput
```

## 5. Start the application

```bash
python manage.py createsuperuser
python manage.py collectstatic --noinput
python manage.py runserver
```

Visit `http://127.0.0.1:8000/` for the site and `http://127.0.0.1:8000/admin/` for administration.

For a production-like process manager:

```bash
gunicorn hirematrix.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 120
```

Static files are written to `staticfiles/` by `collectstatic`; this project does not bundle WhiteNoise, so a web server or proxy must serve them in production.

## 6. Celery and Redis

Install and start Redis locally, then run a worker:

```bash
export CELERY_BROKER_URL="redis://localhost:6379/0"
export CELERY_RESULT_BACKEND="redis://localhost:6379/1"
redis-server
celery -A hirematrix worker --loglevel=info
```

On Windows, run the Redis service and the worker in separate terminals with the same environment variables. If you do not want Redis, set `CELERY_TASK_ALWAYS_EAGER=1` and tasks execute synchronously inside the web process.

The worker handles notification email, resume re-parsing, match refreshes, interview reminders, and report generation.

## 7. Tests and checks

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --verbosity 1
```

CI runs the same commands on Python 3.12 with eager Celery tasks and SQLite. `makemigrations --check --dry-run` detects model drift.

## 8. Sample data

`samples/resumes/` contains fictional plain-text resumes and `samples/job_descriptions/` contains fictional postings. They contain no real personal data and can be copied into the UI to exercise parsing and matching.

## 9. Privacy and AI guardrails

- Resumes are stored in `private_media/`, served only through the permission-checking `/protected-media/` view, and recorded in the audit log when downloaded. Do not expose `private_media/` as a static directory.
- The candidate privacy center records consent/deletion requests and can remove resumes, applications, assessments, skills, and notifications.
- Matching is a weighted heuristic with TF-IDF similarity, not a trained hiring model. No spaCy models are bundled, and external AI is off by default.
- Protected attributes are sanitized before scoring and never used for ranking; the assessment records which attributes were ignored.
- No automatic hiring decisions are made: scores and explanations support human review only.

## 10. Optional Docker setup

Copy `.env.example` to `.env`, set a strong `POSTGRES_PASSWORD`, then:

```bash
docker compose up --build
```

Compose defines `db` (PostgreSQL), `redis`, `web`, and `celery`, with healthchecks and named volumes for database, Redis, private media, and collected static files. The web service generates initial migrations, migrates, and collects static files before serving. Docker is not needed for any step above.

## Troubleshooting

| Symptom | Check |
| --- | --- |
| `ModuleNotFoundError` | Activate the virtual environment and reinstall `requirements.txt` |
| Database connection refused | Verify `DATABASE_URL` and that PostgreSQL is running |
| Celery tasks stay queued | Verify Redis URL and that a worker is running, or use eager mode |
| Uploaded file cannot be downloaded | Confirm access through `/protected-media/`, not a direct path |
| Static files missing in production | Run `collectstatic` and configure a proxy to serve `staticfiles/` |
| `migrate` reports a dependency on an app with no migrations | Confirm the app is in `INSTALLED_APPS` and its `migrations/` package is present |
