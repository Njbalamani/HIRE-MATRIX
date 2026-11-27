# HireMatrix

[![CI](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml/badge.svg)](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml)

**Explainable, human-in-the-loop recruitment and applicant tracking system built with Django 6.1.**

HireMatrix stores job postings, parses resumes into a private candidate workspace, compares posted skill requirements with candidate evidence, schedules interviews, records decisions, and maintains a complete audit trail. It is designed to support recruiters, not replace them.

> **Hiring safeguard:** match scores are advisory explanations only. HireMatrix never rejects, shortlists, hires, or replaces human review, and protected attributes are removed before matching.

| Project | Detail |
| --- | --- |
| Repository | [Njbalamani/HIRE-MATRIX](https://github.com/Njbalamani/HIRE-MATRIX) |
| Runtime | Python 3.12, Django 6.1 |
| API | Django REST Framework |
| Database | PostgreSQL via `DATABASE_URL`; SQLite for local development |
| Async | Celery with Redis |
| License | MIT |
| Author | N J Bala Manikantan |

## Table of contents

- [Why HireMatrix](#why-hirematrix)
- [Feature map](#feature-map)
- [System architecture](#system-architecture)
- [Recruitment workflow](#recruitment-workflow)
- [Explainable scoring flow](#explainable-scoring-flow)
- [Data model](#data-model)
- [Requirements](#requirements)
- [Installation](#installation)
- [Environment configuration](#environment-configuration)
- [Docker deployment](#docker-deployment)
- [Verification](#verification)
- [API overview](#api-overview)
- [Privacy and security](#privacy-and-security)
- [Project structure](#project-structure)
- [Documentation](#documentation)
- [License](#license)

## Why HireMatrix

Traditional applicant tracking systems often treat ranking as a black box. HireMatrix keeps each recommendation explainable and reviewable:

- Every score shows which posted skills were matched, which are missing, and how each factor contributed.
- Protected characteristics are sanitized before similarity scoring.
- Extracted resume data can be corrected by a person.
- Candidates, recruiters, and administrators have separate role-scoped workspaces.
- Sensitive files stay outside the public media root and are served through permission-checked views.
- Notifications, status changes, report generation, and API mutations are recorded in the audit log.

## Feature map

| Area | Capabilities |
| --- | --- |
| Accounts | Custom user roles, company profiles, registration, candidate/recruiter profiles, admin role management |
| Jobs | Draft/publish/close lifecycle, skill requirements, search filters, recruiter-owned postings |
| Resumes | Private uploads, TXT/PDF/DOCX extraction, checksum tracking, correction workflow, manual skills |
| Matching | Skills 40%, experience 20%, text similarity 20%, education 10%, certifications 10% |
| Applications | Candidate submissions, recruiter pipeline controls, explainable match detail, recommendations |
| Interviews | Scheduling, interviewer assignment, feedback, status changes, calendar/ICS export |
| Analytics | Dashboards, report generation, scoped recruiter and administrator views |
| Platform | RBAC, audit log, notifications, privacy center, protected media, DRF API, Celery tasks |

## System architecture

```mermaid
flowchart LR
    Browser["Candidate / Recruiter / Admin"] --> Django["Django 6.1 views + DRF API"]
    Django --> Auth["Accounts + role permissions"]
    Django --> Jobs["Jobs, skills, requirements"]
    Django --> Resumes["Private resumes + extraction"]
    Django --> Applications["Applications + assessments"]
    Django --> Interviews["Interviews + feedback"]
    Django --> Analytics["Dashboards + reports"]
    Django --> Audit["Audit log + notifications"]
    Django --> DB[("PostgreSQL via DATABASE_URL<br/>or local SQLite")]
    Django --> Private[("private_media<br/>not publicly served")]
    Private --> Protected["Protected-media permission view"]
    Protected --> Django
    Django --> Broker["Celery broker: Redis"]
    Broker --> Worker["Celery worker"]
    Worker --> Resumes
    Worker --> Applications
    Worker --> Analytics
    Worker --> Mail["Email backend"]
    Worker --> DB
```

Native static assets are served during development by Django. Production deployments should collect static files and serve `staticfiles/` through a proxy or object storage. WhiteNoise is intentionally not bundled.

## Recruitment workflow

```mermaid
sequenceDiagram
    participant C as Candidate
    participant R as Recruiter
    participant H as HireMatrix
    participant W as Celery Worker

    R->>H: Create and publish job with skill requirements
    C->>H: Upload resume and submit application
    H->>H: Sanitize protected attributes
    H->>H: Build explainable match assessment
    H->>R: Create new-application notification
    R->>H: Review explanation and update status
    R->>H: Schedule interview
    H->>C: Create interview notification and ICS link
    R->>H: Submit private interview feedback
    H->>H: Record audit events for decisions and mutations
    H->>C: Publish status through candidate workspace
```

## Explainable scoring flow

```mermaid
flowchart TD
    A["Published job requirements"] --> B["Sanitize candidate and job text"]
    C["Resume extraction and candidate profile"] --> B
    B --> D["Skill score 40%"]
    B --> E["Experience score 20%"]
    B --> F["TF-IDF similarity 20%"]
    B --> G["Education score 10%"]
    B --> H["Certification score 10%"]
    D --> I["Weighted advisory score"]
    E --> I
    F --> I
    G --> I
    H --> I
    I --> J["Matched skills + missing skills + plain-language explanation"]
    J --> K["Human review and documented decision"]
```

The scorer is a weighted heuristic with a scikit-learn TF-IDF/cosine component and a token-overlap fallback. No trained hiring model is bundled, and external AI integration is disabled by default.

## Data model

```mermaid
erDiagram
    USER ||--o{ COMPANY : creates
    USER ||--o| CANDIDATE_PROFILE : has
    USER ||--o| RECRUITER_PROFILE : has
    COMPANY ||--o{ RECRUITER_PROFILE : employs
    COMPANY ||--o{ JOB_POSTING : owns
    USER ||--o{ JOB_POSTING : publishes
    JOB_POSTING ||--o{ JOB_REQUIREMENT : requires
    JOB_SKILL ||--o{ JOB_REQUIREMENT : appears_in
    USER ||--o{ RESUME : uploads
    RESUME ||--o| RESUME_EXTRACTION : produces
    USER ||--o{ CANDIDATE_SKILL : declares
    JOB_SKILL ||--o{ CANDIDATE_SKILL : describes
    USER ||--o{ APPLICATION : submits
    JOB_POSTING ||--o{ APPLICATION : receives
    RESUME ||--o{ APPLICATION : attaches_to
    APPLICATION ||--o{ MATCH_ASSESSMENT : evaluated_by
    APPLICATION ||--o{ INTERVIEW_SCHEDULE : schedules
    INTERVIEW_SCHEDULE ||--o{ INTERVIEW_FEEDBACK : collects
    USER ||--o{ NOTIFICATION : receives
    USER ||--o{ AUDIT_LOG : performs
    USER ||--o{ REPORT : generates
```

See [docs/ER_DIAGRAM.md](docs/ER_DIAGRAM.md) for the full field-level diagram.

## Requirements

| Requirement | Version / notes |
| --- | --- |
| Python | 3.12 or newer; verified on 3.12.10 |
| Django | 6.1 |
| Django REST Framework | 3.18+ |
| Celery | 5.7+ |
| Redis | 7+ recommended; optional in eager-task development |
| PostgreSQL | 16+ recommended; `psycopg2-binary` included |
| Resume parsing | `pypdf`, `python-docx`, plain text |
| Matching | `scikit-learn` TF-IDF and rule-based scoring |
| Docker | Optional; Compose includes PostgreSQL, Redis, web, and worker |
| spaCy | Listed for vocabulary compatibility; no language model is bundled or required |

Python packages are pinned in [requirements.txt](requirements.txt). Install them with a virtual environment; do not install system-wide.

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/Njbalamani/HIRE-MATRIX.git Hire-Matrix
cd Hire-Matrix
```

### 2. Create and activate a virtual environment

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

### 3. Generate a secret key

Native Django processes read environment variables directly and do **not** load `.env` automatically.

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

### 4. Apply migrations and start the server

```bash
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Open <http://127.0.0.1:8000/> and <http://127.0.0.1:8000/admin/>. Initial migrations are checked in, so `makemigrations` is not required for a normal setup.

For Celery and Redis in development:

```bash
export CELERY_BROKER_URL="redis://localhost:6379/0"
export CELERY_RESULT_BACKEND="redis://localhost:6379/1"
redis-server
celery -A hirematrix worker --loglevel=info
```

For local work without Redis, set `CELERY_TASK_ALWAYS_EAGER=1` so tasks run in-process.

## Environment configuration

| Variable | Purpose | Default |
| --- | --- | --- |
| `DJANGO_SECRET_KEY` | Django cryptographic signing key | Generated in development; required in production |
| `DJANGO_DEBUG` | Debug mode | `0` |
| `ENVIRONMENT` | `development` or `production` | `development` |
| `ALLOWED_HOSTS` | Comma-separated allowed hosts | `127.0.0.1,localhost` |
| `DATABASE_URL` | PostgreSQL connection URL | SQLite `db.sqlite3` |
| `CELERY_BROKER_URL` | Celery broker | Empty unless set |
| `CELERY_RESULT_BACKEND` | Celery result store | Empty unless set |
| `CELERY_TASK_ALWAYS_EAGER` | Run tasks in-process | `0` |
| `EMAIL_BACKEND` | Django email backend | Console backend in `.env.example` |
| `DEFAULT_FROM_EMAIL` | Sender address | `HireMatrix <no-reply@hirematrix.local>` |
| `ENABLE_EXTERNAL_AI` | External AI toggle; off by default | `0` |
| `SECURE_HSTS_SECONDS` | Production HSTS duration | `31536000` |
| `POSTGRES_DB` / `POSTGRES_USER` / `POSTGRES_PASSWORD` | Docker Compose database settings | Set in `.env` |

Production startup rejects placeholder or short secret keys, `DJANGO_DEBUG=1`, and wildcard `ALLOWED_HOSTS`.

## Docker deployment

After copying `.env.example` to `.env` and setting a strong `POSTGRES_PASSWORD`:

```bash
docker compose up --build
```

Compose starts:

- PostgreSQL 16 with a healthcheck and persistent volume
- Redis 7 with a healthcheck and persistent volume
- Web service with Gunicorn, migrations, and static collection
- Celery worker with private media mounted

The application is available at <http://127.0.0.1:8000/>.

## Verification

Run the same checks used by CI:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --verbosity 1
python manage.py collectstatic --noinput
```

`makemigrations --check --dry-run` fails if models drift away from the checked-in migrations.

## API overview

Obtain a token from `POST /api/token/` and send it as `Authorization: Token <token>`.

| Resource | Route |
| --- | --- |
| Users | `/api/users/` |
| Companies | `/api/companies/` |
| Candidate profiles | `/api/candidate-profiles/` |
| Recruiter profiles | `/api/recruiter-profiles/` |
| Job skills | `/api/job-skills/` |
| Jobs | `/api/jobs/` |
| Resumes | `/api/resumes/` |
| Candidate skills | `/api/candidate-skills/` |
| Applications | `/api/applications/` |
| Match assessments | `/api/matches/` |
| Interviews | `/api/interviews/` |
| Interview feedback | `/api/interview-feedback/` |
| Reports | `/api/reports/` |

All endpoints require authentication and role-scoped access. Candidate-specific fields such as recruiter notes and private interview feedback are excluded from candidate responses.

## Privacy and security

- Uploaded resumes live in `private_media/`, outside the public static/media URL space.
- `MEDIA_URL` is `/protected-media/`; every download passes a permission check and records an audit event.
- Registration cannot join an existing company by name; recruiters cannot self-assign another company.
- API uploads enforce extension and size checks; application status and recruiter notes cannot be injected by candidates.
- Interview feedback and notes are hidden from candidates in both HTML views and API responses.
- Protected attributes and candidate identity terms are scrubbed before matching.
- Production configuration enforces safe debug, host, and secret-key settings.

## Project structure

```text
Hire-Matrix/
├── apps/
│   ├── accounts/       # Users, companies, profiles, registration
│   ├── core/           # Permissions, audit, notifications, tasks, privacy
│   ├── jobs/           # Job postings, skills, requirements
│   ├── resumes/        # Private uploads, parsing, corrections
│   ├── applications/   # Submissions, explainable matcher, recommendations
│   ├── interviews/     # Scheduling, feedback, ICS export
│   └── analytics/      # Dashboards and reports
├── docs/               # Architecture and ER diagrams
├── hirematrix/         # Settings, URLs, Celery app
├── samples/            # Fictional resumes and job descriptions
├── static/             # CSS and JavaScript
├── templates/          # HTML views
├── tests/              # Shared test helpers
├── .env.example
├── docker-compose.yml
├── Dockerfile
├── requirements.txt
└── manage.py
```

## Documentation

- [Installation guide](INSTALLATION.md)
- [Architecture](docs/ARCHITECTURE.md)
- [ER diagram](docs/ER_DIAGRAM.md)

## License

MIT License. Copyright (c) 2026 **N J Bala Manikantan**. See [LICENSE](LICENSE).
