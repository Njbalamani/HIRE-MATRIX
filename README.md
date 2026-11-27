# HIRE-MATRIX

[![CI](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml/badge.svg)](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml)

Professional repository for **HireMatrix**, an explainable, human-in-the-loop recruitment and applicant tracking system built with Django 6.1.

The deployable Django project is inside [`Hire-Matrix/`](Hire-Matrix/). Detailed project documentation is in [`Hire-Matrix/README.md`](Hire-Matrix/README.md).

## Table of contents

- [Repository structure](#repository-structure)
- [Why root-level files remain](#why-root-level-files-remain)
- [System architecture](#system-architecture)
- [Recruitment workflow](#recruitment-workflow)
- [Explainable scoring flow](#explainable-scoring-flow)
- [Requirements](#requirements)
- [Quick start](#quick-start)
- [Verification](#verification)
- [Documentation](#documentation)
- [License](#license)

## Repository structure

```mermaid
flowchart LR
    Root["HIRE-MATRIX repository root"] --> Project["Hire-Matrix/ deployable Django project"]
    Root --> README["README.md repository overview"]
    Root --> License["LICENSE MIT attribution"]
    Root --> CI[".github/workflows/ci.yml GitHub Actions"]
    Root --> Ignore[".gitignore repository-level ignores"]
    Project --> Apps["apps/"]
    Project --> Config["hirematrix/"]
    Project --> Templates["templates/ + static/"]
    Project --> Docs["docs/ + INSTALLATION.md"]
    Project --> Requirements["requirements.txt + Dockerfile"]
```

```text
HIRE-MATRIX/
├── .github/workflows/ci.yml
├── .gitignore
├── LICENSE
├── README.md
└── Hire-Matrix/
    ├── apps/
    ├── docs/
    ├── hirematrix/
    ├── samples/
    ├── static/
    ├── templates/
    ├── tests/
    ├── Dockerfile
    ├── docker-compose.yml
    ├── INSTALLATION.md
    ├── LICENSE
    ├── README.md
    ├── manage.py
    └── requirements.txt
```

## Why root-level files remain

GitHub only runs workflow files located at `.github/workflows/` in the repository root, so the CI file must stay there. Its `working-directory` is set to `Hire-Matrix`, and all project commands run from that folder.

The root `README.md`, `LICENSE`, and `.gitignore` are repository-level files. The complete deployable application, including its own professional README and license, is inside `Hire-Matrix/`.

| Item | Location |
| --- | --- |
| Deployable Django project | [`Hire-Matrix/`](Hire-Matrix/) |
| Project README | [`Hire-Matrix/README.md`](Hire-Matrix/README.md) |
| Installation guide | [`Hire-Matrix/INSTALLATION.md`](Hire-Matrix/INSTALLATION.md) |
| Architecture and diagrams | [`Hire-Matrix/docs/ARCHITECTURE.md`](Hire-Matrix/docs/ARCHITECTURE.md) |
| ER diagram | [`Hire-Matrix/docs/ER_DIAGRAM.md`](Hire-Matrix/docs/ER_DIAGRAM.md) |
| CI workflow | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| License | [LICENSE](LICENSE) |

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
    Worker --> DB
```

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
    W->>H: Process async extraction and reports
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
    I --> J["Matched + missing skills and plain-language explanation"]
    J --> K["Human review and documented decision"]
```

Match scores are advisory explanations only. HireMatrix never rejects, shortlists, hires, or replaces human review.

## Requirements

| Requirement | Version / notes |
| --- | --- |
| Python | 3.12 or newer; verified on 3.12.10 |
| Django | 6.1 |
| Django REST Framework | 3.18+ |
| Celery | 5.7+ |
| Redis | 7+ recommended; optional with eager tasks |
| PostgreSQL | 16+ recommended; SQLite for local development |
| Resume parsing | `pypdf`, `python-docx`, plain text |
| Matching | `scikit-learn` TF-IDF and rule-based scoring |
| Docker | Optional; Compose includes PostgreSQL, Redis, web, and worker |

## Quick start

```bash
git clone https://github.com/Njbalamani/HIRE-MATRIX.git
cd HIRE-MATRIX/Hire-Matrix
python -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Windows users should activate the environment with `.\.venv\Scripts\Activate.ps1` instead of `source .venv/bin/activate`.

## Verification

Run the project checks from inside `Hire-Matrix/`:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py migrate --noinput
python manage.py test --verbosity 1
python manage.py collectstatic --noinput
```

## Documentation

- [`Hire-Matrix/README.md`](Hire-Matrix/README.md) — full project documentation
- [`Hire-Matrix/INSTALLATION.md`](Hire-Matrix/INSTALLATION.md) — installation guide
- [`Hire-Matrix/docs/ARCHITECTURE.md`](Hire-Matrix/docs/ARCHITECTURE.md) — architecture
- [`Hire-Matrix/docs/ER_DIAGRAM.md`](Hire-Matrix/docs/ER_DIAGRAM.md) — ER diagram

## License

MIT License. Copyright (c) 2026 **N J Bala Manikantan**. See [LICENSE](LICENSE).
