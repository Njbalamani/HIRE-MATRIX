# HIRE-MATRIX

[![CI](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml/badge.svg)](https://github.com/Njbalamani/HIRE-MATRIX/actions/workflows/ci.yml)

Professional repository for **HireMatrix**, an explainable, human-in-the-loop recruitment and applicant tracking system built with Django 6.1.

| Item | Location |
| --- | --- |
| Deployable Django project | [`Hire-Matrix/`](Hire-Matrix/) |
| Project README | [`Hire-Matrix/README.md`](Hire-Matrix/README.md) |
| Installation guide | [`Hire-Matrix/INSTALLATION.md`](Hire-Matrix/INSTALLATION.md) |
| Architecture and diagrams | [`Hire-Matrix/docs/ARCHITECTURE.md`](Hire-Matrix/docs/ARCHITECTURE.md) |
| ER diagram | [`Hire-Matrix/docs/ER_DIAGRAM.md`](Hire-Matrix/docs/ER_DIAGRAM.md) |
| CI workflow | [`.github/workflows/ci.yml`](.github/workflows/ci.yml) |
| License | [LICENSE](LICENSE) |

## Repository layout

```text
HIRE-MATRIX/
├── Hire-Matrix/              # Django application and deployment files
│   ├── apps/
│   ├── docs/
│   ├── hirematrix/
│   ├── samples/
│   ├── static/
│   ├── templates/
│   ├── tests/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── manage.py
│   ├── README.md
│   └── requirements.txt
└── README.md                 # Repository overview
```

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

The full professional project documentation, including Mermaid architecture diagrams, workflow charts, ER diagrams, environment configuration, Docker deployment, and API notes, is in [`Hire-Matrix/README.md`](Hire-Matrix/README.md).

## Verification

Run the project checks from inside `Hire-Matrix/`:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test --verbosity 1
python manage.py collectstatic --noinput
```

## License

MIT License. Copyright (c) 2026 **N J Bala Manikantan**. See [LICENSE](LICENSE).
