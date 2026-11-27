from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.models import RecruiterProfile
from apps.core.models import AuditLog
from apps.jobs.forms import JobPostingForm, JobSearchForm
from apps.jobs.models import JobPosting, JobRequirement, JobSkill
from tests.factories import EMPTY_TEMPLATES, create_company, create_job, create_user

User = get_user_model()


def job_form_data(**overrides):
    data = {
        "title": "Form Synthetic Engineer",
        "description": "Synthetic description used by job form tests.",
        "responsibilities": "Build and maintain synthetic services.",
        "location": "Remote",
        "employment_type": "full_time",
        "work_mode": "remote",
        "seniority": "Mid",
        "experience_min_years": "2",
        "experience_max_years": "5",
        "salary_min": "80000.00",
        "salary_max": "120000.00",
        "status": JobPosting.STATUS_DRAFT,
        "skills": [],
        "new_skills": "",
    }
    data.update(overrides)
    return data


class JobModelTests(TestCase):
    def test_skill_slug_and_unique_job_slug_generation(self):
        skill = JobSkill.objects.create(name="Django REST Framework")
        self.assertEqual(skill.slug, "django-rest-framework")
        company = create_company("Job Model Synthetic Co")
        first = create_job(company, title="Backend Engineer", status=JobPosting.STATUS_PUBLISHED)
        second = create_job(company, title="Backend Engineer", status=JobPosting.STATUS_PUBLISHED)
        self.assertEqual(first.slug, f"backend-engineer-{company.pk}")
        self.assertEqual(second.slug, f"backend-engineer-{company.pk}-2")
        self.assertIsNotNone(first.published_at)

    def test_clean_rejects_invalid_experience_range(self):
        job = create_job(create_company("Experience Range Co"), experience_min_years=5, experience_max_years=3)
        with self.assertRaises(ValidationError):
            job.full_clean()

    def test_clean_rejects_invalid_salary_range(self):
        job = create_job(create_company("Salary Range Co"), salary_min=Decimal("90000"), salary_max=Decimal("60000"))
        with self.assertRaises(ValidationError):
            job.full_clean()

    def test_clean_rejects_closing_at_before_publication(self):
        published_at = timezone.now() + timedelta(days=1)
        job = create_job(
            create_company("Closing Range Co"),
            published_at=published_at,
            closes_at=timezone.now(),
        )
        with self.assertRaises(ValidationError):
            job.full_clean()

    def test_is_open_and_days_open(self):
        company = create_company("Job Open Co")
        draft = create_job(company, title="Draft Role", status=JobPosting.STATUS_DRAFT)
        open_job = create_job(
            company,
            title="Open Role",
            status=JobPosting.STATUS_PUBLISHED,
            closes_at=timezone.now() + timedelta(days=7),
        )
        expired = create_job(
            company,
            title="Expired Role",
            status=JobPosting.STATUS_PUBLISHED,
            closes_at=timezone.now() - timedelta(days=1),
        )
        self.assertFalse(draft.is_open)
        self.assertEqual(draft.days_open, 0)
        self.assertTrue(open_job.is_open)
        self.assertGreaterEqual(open_job.days_open, 0)
        self.assertFalse(expired.is_open)

    def test_requirement_weights(self):
        job = create_job(create_company("Requirement Co"))
        skill = JobSkill.objects.create(name="Python")
        JobRequirement.objects.create(job=job, skill=skill, importance="preferred", weight=Decimal("1.50"))
        self.assertEqual(job.requirement_weights(), {"Python": Decimal("1.50")})


class JobFormTests(TestCase):
    def test_form_creates_job_with_existing_and_new_skills(self):
        existing = JobSkill.objects.create(name="Python")
        form = JobPostingForm(
            data=job_form_data(skills=[existing.pk], new_skills="Django, Celery"),
            instance=JobPosting(company=create_company("Form Create Co")),
        )
        self.assertTrue(form.is_valid(), form.errors)
        job = form.save()
        self.assertEqual(job.requirements.count(), 3)
        self.assertTrue(JobSkill.objects.filter(name__iexact="Django").exists())
        self.assertTrue(JobSkill.objects.filter(name__iexact="Celery").exists())
        self.assertEqual(job.get_absolute_url(), reverse("jobs:detail", args=[job.slug]))

    def test_form_replaces_requirements_on_update(self):
        company = create_company("Form Update Co")
        job = create_job(company, title="Form Update Role")
        old_skill = JobSkill.objects.create(name="Flask")
        new_skill = JobSkill.objects.create(name="React")
        JobRequirement.objects.create(job=job, skill=old_skill)
        form = JobPostingForm(data=job_form_data(skills=[new_skill.pk], new_skills=""), instance=job)
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(list(updated.requirements.values_list("skill__name", flat=True)), ["React"])

    def test_job_search_form_accepts_filters(self):
        form = JobSearchForm(
            data={
                "query": "engineer",
                "location": "remote",
                "employment_type": "full_time",
                "work_mode": "remote",
                "skill": "python",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class JobViewTests(TestCase):
    def setUp(self):
        self.company = create_company("Job View Synthetic Co")
        self.recruiter = create_user("jobs.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("jobs.candidate")

    def test_recruiter_creates_job_with_skills_and_audit(self):
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("jobs:create"),
            job_form_data(title="View Created Engineer", status=JobPosting.STATUS_PUBLISHED, new_skills="Python"),
        )
        job = JobPosting.objects.get(title="View Created Engineer")
        self.assertRedirects(response, reverse("jobs:detail", args=[job.slug]), fetch_redirect_response=False)
        self.assertEqual(job.company, self.company)
        self.assertEqual(job.recruiter, self.recruiter)
        self.assertEqual(job.status, JobPosting.STATUS_PUBLISHED)
        self.assertEqual(list(job.requirements.values_list("skill__name", flat=True)), ["Python"])
        self.assertTrue(AuditLog.objects.filter(action="job.created", object_id=str(job.pk)).exists())

    def test_recruiter_without_company_is_redirected_to_company_creation(self):
        recruiter = create_user("jobs.no.company", role=User.ROLE_RECRUITER)
        self.client.force_login(recruiter)
        response = self.client.post(reverse("jobs:create"), job_form_data(title="No Company Role"))
        self.assertRedirects(response, reverse("accounts:company_create"), fetch_redirect_response=False)
        self.assertFalse(JobPosting.objects.filter(title="No Company Role").exists())

    def test_candidate_cannot_create_job(self):
        self.client.force_login(self.candidate)
        response = self.client.post(reverse("jobs:create"), job_form_data(title="Denied Role"))
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)
        self.assertFalse(JobPosting.objects.filter(title="Denied Role").exists())

    def test_status_changes_set_publication_and_record_audit(self):
        job = create_job(self.company, self.recruiter, title="Status Role")
        self.client.force_login(self.recruiter)
        published = self.client.post(reverse("jobs:status", args=[job.slug, JobPosting.STATUS_PUBLISHED]))
        self.assertRedirects(published, reverse("jobs:detail", args=[job.slug]), fetch_redirect_response=False)
        job.refresh_from_db()
        self.assertEqual(job.status, JobPosting.STATUS_PUBLISHED)
        self.assertIsNotNone(job.published_at)
        self.assertTrue(AuditLog.objects.filter(action="job.published", object_id=str(job.pk)).exists())

        closed = self.client.post(reverse("jobs:status", args=[job.slug, JobPosting.STATUS_CLOSED]))
        self.assertRedirects(closed, reverse("jobs:detail", args=[job.slug]), fetch_redirect_response=False)
        job.refresh_from_db()
        self.assertEqual(job.status, JobPosting.STATUS_CLOSED)
        self.assertTrue(AuditLog.objects.filter(action="job.closed", object_id=str(job.pk)).exists())

    def test_job_detail_counts_views_only_for_published_job(self):
        published = create_job(self.company, self.recruiter, title="Counted Role", status=JobPosting.STATUS_PUBLISHED)
        draft = create_job(self.company, self.recruiter, title="Hidden Draft Role")
        response = self.client.get(reverse("jobs:detail", args=[published.slug]))
        self.assertEqual(response.status_code, 200)
        published.refresh_from_db()
        self.assertEqual(published.views_count, 1)

        self.client.force_login(self.recruiter)
        owner_view = self.client.get(reverse("jobs:detail", args=[draft.slug]))
        self.assertEqual(owner_view.status_code, 200)
        draft.refresh_from_db()
        self.assertEqual(draft.views_count, 0)

        self.client.force_login(self.candidate)
        denied = self.client.get(reverse("jobs:detail", args=[draft.slug]))
        self.assertEqual(denied.status_code, 404)

    def test_job_list_filters_published_jobs_for_anonymous_visitor(self):
        skill = JobSkill.objects.create(name="Python")
        published = create_job(
            self.company,
            self.recruiter,
            title="Filter Backend Engineer",
            status=JobPosting.STATUS_PUBLISHED,
            location="Remote",
            work_mode="remote",
        )
        JobRequirement.objects.create(job=published, skill=skill)
        create_job(self.company, self.recruiter, title="Filter Draft Engineer", location="Remote", work_mode="remote")
        response = self.client.get(
            reverse("jobs:list"),
            {"query": "Filter", "skill": "python", "work_mode": "remote"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["jobs"]), [published])

        self.client.force_login(self.recruiter)
        recruiter_view = self.client.get(reverse("jobs:list"), {"query": "Filter"})
        self.assertEqual(recruiter_view.context["jobs"].count(), 2)


class JobApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.company = create_company("Job API Synthetic Co")
        self.recruiter = create_user("jobs.api.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("jobs.api.candidate")
        self.skill = JobSkill.objects.create(name="Python")
        self.published = create_job(
            self.company,
            self.recruiter,
            title="API Backend Engineer",
            status=JobPosting.STATUS_PUBLISHED,
            location="Remote",
        )
        JobRequirement.objects.create(job=self.published, skill=self.skill)
        self.draft = create_job(self.company, self.recruiter, title="API Backend Engineer")

    def test_anonymous_api_access_is_denied(self):
        response = self.client.get("/api/jobs/", HTTP_ACCEPT="application/json")
        self.assertIn(response.status_code, (401, 403))

    def test_candidate_sees_only_published_jobs_and_can_search(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.get(
            "/api/jobs/",
            {"q": "Backend", "skill": "python", "location": "Remote"},
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row["id"] for row in response.json()["results"]], [self.published.pk])

    def test_recruiter_can_create_publish_and_close_job(self):
        self.client.force_authenticate(user=self.recruiter)
        created = self.client.post(
            "/api/jobs/",
            {
                "title": "API Created Engineer",
                "description": "Synthetic API job description.",
                "company": self.company.pk,
                "status": JobPosting.STATUS_DRAFT,
                "employment_type": "full_time",
                "work_mode": "remote",
                "experience_min_years": 1,
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        job = JobPosting.objects.get(title="API Created Engineer")
        self.assertEqual(job.recruiter, self.recruiter)

        published = self.client.post(f"/api/jobs/{job.pk}/publish/", {}, format="json", HTTP_ACCEPT="application/json")
        self.assertEqual(published.status_code, 200)
        self.assertEqual(published.json()["status"], JobPosting.STATUS_PUBLISHED)

        closed = self.client.post(f"/api/jobs/{job.pk}/close/", {}, format="json", HTTP_ACCEPT="application/json")
        self.assertEqual(closed.status_code, 200)
        job.refresh_from_db()
        self.assertEqual(job.status, JobPosting.STATUS_CLOSED)

    def test_recruiter_cannot_manage_another_company_job(self):
        other_company = create_company("Job API Other Co")
        other_job = create_job(other_company, title="Other Company Role")
        self.client.force_authenticate(user=self.recruiter)
        response = self.client.post(
            f"/api/jobs/{other_job.pk}/publish/",
            {},
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_candidate_cannot_create_job_via_api(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.post(
            "/api/jobs/",
            {"title": "Denied API Role", "description": "Denied", "company": self.company.pk},
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 403)

    def test_candidate_cannot_mutate_job_skills_via_api(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.post(
            "/api/job-skills/",
            {"name": "Unauthorized Synthetic Skill"},
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(JobSkill.objects.filter(name="Unauthorized Synthetic Skill").exists())

    def test_recruiter_without_company_cannot_create_job_via_api(self):
        recruiter = create_user("jobs.api.no.company", role=User.ROLE_RECRUITER)
        RecruiterProfile.objects.get_or_create(user=recruiter)
        self.client.force_authenticate(user=recruiter)
        response = self.client.post(
            "/api/jobs/",
            {
                "title": "No Company API Role",
                "description": "Denied without a company profile.",
                "company": self.company.pk,
                "status": JobPosting.STATUS_DRAFT,
                "employment_type": "full_time",
                "work_mode": "remote",
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(JobPosting.objects.filter(title="No Company API Role").exists())
