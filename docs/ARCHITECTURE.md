# Architecture

## System context

HireMatrix is a modular Django monolith with a Celery worker. Django serves server-rendered pages and a DRF API; PostgreSQL (or SQLite locally) persists domain data; Redis transports background tasks; private media is served only through a permission-checking view.

```mermaid
flowchart TB
    subgraph Clients
        Candidate["Candidate browser"]
        Recruiter["Recruiter browser"]
        Admin["Admin browser"]
        APIClient["API client with token"]
    end

    subgraph Application["Django 6.1 application"]
        URLs["hirematrix.urls / api_urls"]
        Views["App views and DRF viewsets"]
        Permissions["Roles and object permissions"]
        Services["Domain services: parsing, matching, analytics"]
        Tasks["Celery task definitions"]
        Privacy["Audit log, notifications, privacy center"]
    end

    subgraph Infrastructure
        DB[("PostgreSQL / SQLite")]
        Redis[("Redis")]
        Worker["Celery worker"]
        Files[("private_media")]
        Mail["Email backend"]
    end

    Candidate --> URLs
    Recruiter --> URLs
    Admin --> URLs
    APIClient --> URLs
    URLs --> Views
    Views --> Permissions
    Views --> Services
    Views --> Privacy
    Services --> DB
    Services --> Files
    Views --> Files
    Tasks --> Redis
    Redis --> Worker
    Worker --> Services
    Worker --> DB
    Worker --> Mail
    Privacy --> DB
```

## Request flow

```mermaid
flowchart LR
    Request["HTTP request"] --> Middleware["Security, session, CSRF, request context"]
    Middleware --> Resolver["URL resolver"]
    Resolver --> Auth["Authentication and role checks"]
    Auth --> View["View or DRF viewset"]
    View --> Service["Service layer"]
    Service --> ORM["Django ORM"]
    ORM --> Database[("Database")]
    View --> Template["Template or JSON response"]
    Template --> Response["HTTP response"]
    View --> Audit["AuditLog / Notification"]
    Audit --> Database
```

## Application modules

| Module | Responsibility |
| --- | --- |
| `apps.accounts` | Custom `User`, `Company`, `CandidateProfile`, `RecruiterProfile`, registration and profile forms |
| `apps.core` | Shared models, audit, permissions, middleware, notifications, tasks, dashboards, privacy center, protected media |
| `apps.jobs` | `JobSkill`, `JobPosting`, `JobRequirement`, job browsing and management |
| `apps.resumes` | Private resume storage, text extraction, structured extraction, candidate skills |
| `apps.applications` | Applications, explainable `MatchAssessment`, job recommendations |
| `apps.interviews` | Interview schedules, feedback, reminders |
| `apps.analytics` | Dashboards and generated reports |

## Resume and matching pipeline

```mermaid
flowchart TD
    Upload["Candidate uploads PDF, DOCX or TXT"] --> Store["Store in private_media with UUID name and SHA-256 checksum"]
    Store --> Parse["Celery task or synchronous parse_resume"]
    Parse --> Text["Extract text: pypdf / python-docx / plain text"]
    Text --> Fields["Regex and vocabulary extraction: skills, education, experience, certifications"]
    Fields --> Extraction["ResumeExtraction + CandidateSkill records"]
    Extraction --> Apply["Candidate applies to a job"]
    Apply --> Sanitize["Sanitize names, contacts and protected attributes"]
    Sanitize --> Score["Weighted score: skills 40, experience 20, similarity 20, education 10, certification 10"]
    Score --> Similarity["scikit-learn TF-IDF cosine with token-overlap fallback"]
    Similarity --> Explanation["Matched/missing skills and factor explanation"]
    Explanation --> Assessment["Latest MatchAssessment"]
    Assessment --> Human["Human review and interview feedback"]
```

Jobs declare required, preferred, and bonus skills through `JobRequirement` with numeric weights. Those weights drive the skill component of the score. Matching uses only job-related text and candidate evidence.

## Background work

`hirematrix/celery.py` creates the Celery app from `django.conf:settings` with the `CELERY_` namespace and autodiscovers app tasks. `apps/core/tasks.py` defines `send_notification_email`, `reparse_resume_task`, `refresh_match_assessment_task`, `send_interview_reminders`, and `generate_report_task`. Redis is the default broker and result backend; `CELERY_TASK_ALWAYS_EAGER=1` runs tasks in-process for local development and CI.

## Configuration

All configuration is read with `os.getenv` in `hirematrix/settings.py`. `DATABASE_URL` is parsed into PostgreSQL settings; otherwise SQLite is used. `CELERY_BROKER_URL`, `CELERY_RESULT_BACKEND`, `EMAIL_*`, `ENABLE_EXTERNAL_AI`, `EXTERNAL_AI_ENDPOINT`, and `EXTERNAL_AI_KEY` are environment-driven. There is no `django-environ` integration and no WhiteNoise middleware. In production (`ENVIRONMENT=production` and `DJANGO_DEBUG=0`) HTTPS, secure cookies, proxy SSL headers, and HSTS are enabled.

## Data protection and AI limits

- `MEDIA_ROOT` points at `private_media/`; `MEDIA_URL` is `/protected-media/`. The `core.protected_media` view validates paths, ownership/role permissions, and writes an audit event before streaming a download.
- The privacy center supports consent flags, deletion requests, and candidate-initiated removal of sensitive records.
- `AuditLog` records actor, action, model, object, IP address, and detail for sensitive operations.
- The scorer is a transparent heuristic rather than a trained model. Extraction can be manually corrected; missing or ambiguous evidence lowers confidence.
- Protected attributes are stripped before scoring and listed in `MatchAssessment.protected_attributes_ignored`. No automatic hiring decision is made anywhere in the pipeline; humans own shortlisting, interviews, offers, and rejection.
- spaCy appears only in the recognized skill vocabulary; no spaCy model is downloaded or bundled by this project. External AI is disabled unless explicitly configured.

## Deployment notes

`Dockerfile` builds a Python 3.12 image and runs Gunicorn against `hirematrix.wsgi:application`. Compose provides PostgreSQL, Redis, web, and Celery services with healthchecks and persistent volumes, and runs migrations plus `collectstatic` at web startup. Native deployments should run the same commands in a release step and serve `staticfiles/` from a proxy because WhiteNoise is not configured.

## Verification

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --verbosity 1
python manage.py collectstatic --noinput
```

Initial migrations are checked in. `makemigrations --check --dry-run` verifies that the models match them.
