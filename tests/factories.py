import hashlib
import tempfile

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.template import Origin
from django.template.loaders.base import Loader as BaseLoader
from django.test import TestCase, override_settings

from apps.accounts.models import Company
from apps.jobs.models import JobPosting
from apps.resumes.models import Resume

settings.MIGRATION_MODULES = {
    **getattr(settings, "MIGRATION_MODULES", {}),
    **{label: None for label in ("accounts", "core", "jobs", "resumes", "applications", "interviews", "analytics")},
}


class BlankTemplateLoader(BaseLoader):
    is_usable = True

    def get_template_sources(self, template_name):
        yield Origin(name=template_name, template_name=template_name, loader=self)

    def get_contents(self, origin):
        return ""


EMPTY_TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": False,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context_processors.hirematrix_context",
            ],
            "loaders": ["tests.factories.BlankTemplateLoader"],
        },
    }
]

DEFAULT_RESUME_TEXT = """Python developer with 5 years experience.
Bachelor of Science, 2017
AWS Certified
Skills: Python, Django, PostgreSQL
"""


def create_user(username, role="candidate", **kwargs):
    defaults = {
        "email": f"{username}@example.test",
        "password": "SyntheticPassw0rd!",
        "role": role,
    }
    defaults.update(kwargs)
    return get_user_model().objects.create_user(username=username, **defaults)


def create_company(name, created_by=None, **kwargs):
    return Company.objects.create(name=name, created_by=created_by, **kwargs)


def create_job(company, recruiter=None, title="Synthetic Role", status=JobPosting.STATUS_DRAFT, **kwargs):
    defaults = {
        "recruiter": recruiter,
        "title": title,
        "description": "Synthetic back-end role used for test assertions.",
        "status": status,
    }
    defaults.update(kwargs)
    return JobPosting.objects.create(company=company, **defaults)


def txt_upload(filename="synthetic_resume.txt", text=None):
    return SimpleUploadedFile(filename, (text if text is not None else DEFAULT_RESUME_TEXT).encode("utf-8"), content_type="text/plain")


def create_txt_resume(candidate, text=None, filename="synthetic_resume.txt", title="Synthetic resume"):
    return Resume.objects.create(
        candidate=candidate,
        title=title,
        file=txt_upload(filename, text),
        original_name=filename,
        content_type="text/plain",
    )


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class TemporaryMediaTestCase(TestCase):
    def setUp(self):
        super().setUp()
        self.media_directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.media_directory.cleanup)
        self.media_override = override_settings(MEDIA_ROOT=self.media_directory.name)
        self.media_override.enable()
        self.addCleanup(self.media_override.disable)
