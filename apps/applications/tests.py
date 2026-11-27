from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import IntegrityError, transaction
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.applications.forms import ApplicationForm, ApplicationStatusForm
from apps.applications.models import Application, MatchAssessment
from apps.applications.services import (
    build_payload,
    certification_assessment,
    education_assessment,
    experience_assessment,
    recommend_jobs_for_candidate,
    sanitize_for_matching,
    save_assessment,
    semantic_similarity,
    skill_assessment,
    token_similarity,
)
from apps.core.models import AuditLog, Notification
from apps.jobs.models import JobPosting, JobRequirement, JobSkill, get_or_create_job_skill
from apps.resumes.models import ResumeExtraction
from apps.resumes.services import parse_resume
from tests.factories import EMPTY_TEMPLATES, TemporaryMediaTestCase, create_company, create_job, create_txt_resume, create_user

User = get_user_model()


def make_extraction(resume, **overrides):
    defaults = {
        "skills": ["python", "django"],
        "education": [{"degree": "Bachelor of Science, 2017"}],
        "experience": [{"role": "Python developer", "context": "Python developer with Django"}],
        "certifications": ["AWS Certified"],
        "experience_years": 4,
        "summary": "Synthetic matching summary.",
        "keywords": ["python", "django"],
        "confidence": Decimal("85.00"),
    }
    defaults.update(overrides)
    return ResumeExtraction.objects.create(resume=resume, **defaults)


class ApplicationModelAndFormTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.company = create_company("Application Model Synthetic Co")
        self.recruiter = create_user("applications.model.recruiter", role=User.ROLE_RECRUITER)
        self.job = create_job(self.company, self.recruiter, title="Model Engineer", status=JobPosting.STATUS_PUBLISHED)
        self.candidate = create_user("applications.model.candidate")
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)

    def test_mark_status_updates_timestamp_and_rejects_unknown_status(self):
        previous = timezone.now() - timedelta(days=2)
        Application.objects.filter(pk=self.application.pk).update(status_updated_at=previous)
        self.application.refresh_from_db()
        self.application.mark_status(Application.STATUS_SHORTLISTED)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.STATUS_SHORTLISTED)
        self.assertGreater(self.application.status_updated_at, previous)
        with self.assertRaises(ValueError):
            self.application.mark_status("unknown")

    def test_application_form_only_offers_candidate_resumes(self):
        own_resume = create_txt_resume(self.candidate, filename="own_resume.txt")
        other = create_user("applications.other.candidate")
        create_txt_resume(other, filename="other_resume.txt")
        form = ApplicationForm(candidate=self.candidate)
        self.assertEqual(list(form.fields["resume"].queryset), [own_resume])
        self.assertFalse(form.fields["resume"].required)

    def test_application_status_form_accepts_recruiter_notes(self):
        form = ApplicationStatusForm(
            data={"status": Application.STATUS_SCREENING, "recruiter_notes": "Synthetic screening note."},
            instance=self.application,
        )
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(updated.status, Application.STATUS_SCREENING)
        self.assertEqual(updated.recruiter_notes, "Synthetic screening note.")

    def test_duplicate_application_is_rejected(self):
        with self.assertRaises(IntegrityError):
            with transaction.atomic():
                Application.objects.create(candidate=self.candidate, job=self.job)


class MatchingServiceTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.company = create_company("Matching Synthetic Co")
        self.recruiter = create_user("matching.recruiter", role=User.ROLE_RECRUITER)
        self.candidate = create_user("matching.candidate", first_name="Synthetic", last_name="Candidate")
        profile = self.candidate.candidate_profile
        profile.summary = "Date of birth: 1990. Female. Python developer."
        profile.years_experience = 4
        profile.save(update_fields=["summary", "years_experience", "updated_at"])
        self.resume = create_txt_resume(
            self.candidate,
            text="Age 32. Male. Python developer with 5 years experience.\nBachelor of Science, 2017\nAWS Certified\n",
        )
        self.resume.raw_text = "Age 32. Male. Python developer with 5 years experience. AWS Certified."
        self.resume.save(update_fields=["raw_text"])
        make_extraction(self.resume)
        self.job = create_job(
            self.company,
            self.recruiter,
            title="Python Engineer",
            status=JobPosting.STATUS_PUBLISHED,
            description="Bachelor degree and AWS certification required. Python developer.",
            experience_min_years=3,
            experience_max_years=5,
        )
        self.python_skill = JobSkill.objects.create(name="Python")
        self.pytest_skill = JobSkill.objects.create(name="Pytest")
        self.docker_skill = JobSkill.objects.create(name="Docker")
        JobRequirement.objects.create(job=self.job, skill=self.python_skill, importance="required", weight=Decimal("1.00"))
        JobRequirement.objects.create(job=self.job, skill=self.pytest_skill, importance="preferred", weight=Decimal("1.00"))
        JobRequirement.objects.create(job=self.job, skill=self.docker_skill, importance="bonus", weight=Decimal("1.00"))
        self.application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)

    def test_sanitize_for_matching_removes_protected_characteristics_and_contacts(self):
        cleaned = sanitize_for_matching(
            "Date of birth: 1990. Age 32. Female. candidate@example.test +1 555 010 9999. Python developer.",
            names=["Synthetic", "Candidate"],
        )
        self.assertNotIn("1990", cleaned)
        self.assertNotIn("32", cleaned)
        self.assertNotIn("female", cleaned.lower())
        self.assertNotIn("candidate@example.test", cleaned)
        self.assertNotIn("555", cleaned)
        self.assertIn("python developer", cleaned.lower())

        multi_token = sanitize_for_matching(
            "Synthetic Candidate was born 12 May 1990. Religion Christian. She is a Python developer.",
            names=["Synthetic", "Candidate", "Synthetic Candidate"],
        )
        lowered = multi_token.lower()
        self.assertNotIn("synthetic", lowered)
        self.assertNotIn("candidate", lowered)
        self.assertNotIn("1990", lowered)
        self.assertNotIn("christian", lowered)
        self.assertNotIn("religion", lowered)
        self.assertNotIn(" she ", lowered)
        self.assertIn("python developer", lowered)

    def test_skill_assessment_weights_importance(self):
        score, matched, missing = skill_assessment(self.job, {"python", "pytest"})
        self.assertEqual(score, Decimal("84.21"))
        self.assertEqual([item["skill"] for item in matched], ["Python", "Pytest"])
        self.assertEqual([item["skill"] for item in missing], ["Docker"])

    def test_experience_education_and_certification_scores(self):
        experience_score, years = experience_assessment(self.job, self.candidate, self.resume)
        self.assertEqual(experience_score, Decimal("92.50"))
        self.assertEqual(years, 4)
        self.assertEqual(education_assessment(self.job, self.resume), Decimal("100.00"))
        self.assertEqual(certification_assessment(self.job, self.resume), Decimal("100.00"))
        plain_job = create_job(self.company, self.recruiter, title="Plain Role", description="Build software.")
        self.assertEqual(education_assessment(plain_job, self.resume), Decimal("70.00"))
        self.assertEqual(certification_assessment(plain_job, self.resume), Decimal("70.00"))
        plain_score, _ = experience_assessment(plain_job, self.candidate, self.resume)
        self.assertEqual(plain_score, Decimal("75.00"))

    def test_build_payload_explanation_is_explainable_and_sanitized(self):
        payload = build_payload(self.candidate, self.job, self.resume)
        self.assertEqual(
            set(payload),
            {
                "score",
                "skill_score",
                "experience_score",
                "education_score",
                "certification_score",
                "similarity_score",
                "matched_skills",
                "missing_skills",
                "relevant_experience",
                "explanation",
                "protected_attributes_ignored",
                "model_version",
            },
        )
        self.assertGreaterEqual(float(payload["score"]), 0)
        self.assertLessEqual(float(payload["score"]), 100)
        explanation = " ".join(payload["explanation"]).lower()
        self.assertIn("40%", explanation)
        self.assertIn("20%", explanation)
        self.assertIn("human review", explanation)
        self.assertNotIn("date of birth", explanation)
        self.assertNotIn("female", explanation)
        self.assertNotIn("1990", explanation)
        self.assertTrue(payload["protected_attributes_ignored"])
        self.assertEqual(payload["model_version"], settings.AI_MODEL_VERSION)

    def test_save_assessment_marks_previous_assessment_as_not_latest(self):
        payload = build_payload(self.candidate, self.job, self.resume)
        first = save_assessment(self.application, payload)
        second = save_assessment(self.application, payload)
        first.refresh_from_db()
        self.assertFalse(first.is_latest)
        self.assertTrue(second.is_latest)
        self.assertEqual(MatchAssessment.objects.filter(application=self.application).count(), 2)

    def test_recommend_jobs_for_candidate_orders_by_score(self):
        candidate = create_user("recommendations.candidate")
        resume = create_txt_resume(candidate)
        parse_resume(resume)
        matching = create_job(self.company, self.recruiter, title="Recommended Python Role", status=JobPosting.STATUS_PUBLISHED)
        JobRequirement.objects.create(job=matching, skill=self.python_skill)
        non_matching = create_job(self.company, self.recruiter, title="Recommended Docker Role", status=JobPosting.STATUS_PUBLISHED)
        JobRequirement.objects.create(job=non_matching, skill=self.docker_skill)
        results = recommend_jobs_for_candidate(candidate, limit=2)
        self.assertEqual(results[0]["job"], matching)
        self.assertEqual(len(recommend_jobs_for_candidate(candidate, limit=1)), 1)

    def test_token_and_semantic_similarity_helpers(self):
        self.assertAlmostEqual(token_similarity("python django", "django java"), 1 / 3)
        self.assertEqual(semantic_similarity("", "python"), 0.0)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class ApplicationViewTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.company = create_company("Application View Synthetic Co")
        self.recruiter = create_user("applications.view.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("applications.view.candidate")
        self.job = create_job(self.company, self.recruiter, title="View Engineer", status=JobPosting.STATUS_PUBLISHED)
        self.resume = create_txt_resume(self.candidate)
        parse_resume(self.resume)

    def test_apply_creates_application_assessment_audit_and_notification(self):
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("applications:apply", args=[self.job.slug]),
            {"resume": self.resume.pk, "cover_letter": "Synthetic cover letter."},
        )
        application = Application.objects.get(candidate=self.candidate, job=self.job)
        self.assertRedirects(response, reverse("applications:detail", args=[application.pk]), fetch_redirect_response=False)
        self.assertEqual(application.status, Application.STATUS_APPLIED)
        self.assertEqual(application.source, "portal")
        self.assertTrue(MatchAssessment.objects.filter(application=application, is_latest=True).exists())
        self.assertTrue(AuditLog.objects.filter(action="application.submitted", object_id=str(application.pk)).exists())
        self.assertTrue(
            Notification.objects.filter(recipient=self.recruiter, kind="new_application", title="New application received").exists()
        )

    def test_duplicate_application_and_draft_job_are_rejected(self):
        Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("applications:apply", args=[self.job.slug]),
            {"resume": self.resume.pk, "cover_letter": "Duplicate attempt."},
        )
        application = Application.objects.get(candidate=self.candidate, job=self.job)
        self.assertRedirects(response, reverse("applications:detail", args=[application.pk]), fetch_redirect_response=False)
        self.assertEqual(Application.objects.filter(candidate=self.candidate, job=self.job).count(), 1)

        draft = create_job(self.company, self.recruiter, title="Draft View Role")
        self.assertEqual(self.client.get(reverse("applications:apply", args=[draft.slug])).status_code, 404)

    def test_recruiter_status_update_records_audit_and_notifies_candidate(self):
        application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        previous = timezone.now() - timedelta(days=1)
        Application.objects.filter(pk=application.pk).update(status_updated_at=previous)
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("applications:status", args=[application.pk]),
            {"status": Application.STATUS_SHORTLISTED, "recruiter_notes": "Synthetic shortlist note."},
        )
        self.assertRedirects(response, reverse("applications:detail", args=[application.pk]), fetch_redirect_response=False)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.STATUS_SHORTLISTED)
        self.assertGreater(application.status_updated_at, previous)
        audit = AuditLog.objects.get(action="application.status_changed")
        self.assertEqual(audit.detail, {"from": Application.STATUS_APPLIED, "to": Application.STATUS_SHORTLISTED})
        notification = Notification.objects.get(recipient=self.candidate, kind="application_status")
        self.assertIn("Shortlisted", notification.body)

    def test_withdrawal_is_recorded_as_status_and_candidate_cannot_change_status(self):
        application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        application.mark_status(Application.STATUS_INTERVIEW)
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("applications:status", args=[application.pk]),
            {"status": Application.STATUS_WITHDRAWN, "recruiter_notes": "Candidate withdrew."},
        )
        self.assertRedirects(response, reverse("applications:detail", args=[application.pk]), fetch_redirect_response=False)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.STATUS_WITHDRAWN)
        self.assertTrue(Notification.objects.filter(recipient=self.candidate, body__contains="Withdrawn").exists())

        self.client.force_login(self.candidate)
        denied = self.client.post(
            reverse("applications:status", args=[application.pk]),
            {"status": Application.STATUS_HIRED, "recruiter_notes": "Denied attempt."},
        )
        self.assertRedirects(denied, reverse("core:candidate_dashboard"), fetch_redirect_response=False)
        application.refresh_from_db()
        self.assertEqual(application.status, Application.STATUS_WITHDRAWN)

    def test_application_and_match_detail_permissions(self):
        application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        assessment = save_assessment(application, build_payload(self.candidate, self.job, self.resume))
        self.client.force_login(self.candidate)
        detail = self.client.get(reverse("applications:detail", args=[application.pk]))
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.context["match"], assessment)
        match_detail = self.client.get(reverse("applications:match_detail", args=[application.pk]))
        self.assertEqual(match_detail.status_code, 200)
        self.assertEqual(match_detail.context["assessment"], assessment)

        self.client.force_login(create_user("applications.detail.stranger"))
        self.assertEqual(self.client.get(reverse("applications:detail", args=[application.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("applications:match_detail", args=[application.pk])).status_code, 404)

        self.client.force_login(self.recruiter)
        self.assertEqual(self.client.get(reverse("applications:detail", args=[application.pk])).status_code, 200)

    def test_recruiter_list_filters_by_status_and_query(self):
        application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        other_candidate = create_user("applications.list.other")
        Application.objects.create(candidate=other_candidate, job=self.job, status=Application.STATUS_REJECTED)
        self.client.force_login(self.recruiter)
        response = self.client.get(
            reverse("applications:recruiter_list"),
            {"status": Application.STATUS_APPLIED, "q": self.candidate.username},
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(list(response.context["applications"]), [application])

    def test_recommendations_view_returns_scored_jobs(self):
        skill, _ = get_or_create_job_skill("Python")
        job = create_job(self.company, self.recruiter, title="Recommended View Role", status=JobPosting.STATUS_PUBLISHED)
        JobRequirement.objects.create(job=job, skill=skill, importance="required", weight=Decimal("1.00"))
        self.client.force_login(self.candidate)
        response = self.client.get(reverse("applications:recommendations"))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response.context["recommendations"])


class ApplicationApiSecurityTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.company = create_company("Application API Security Co")
        self.recruiter = create_user("applications.api.security.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("applications.api.security.candidate")
        self.job = create_job(self.company, self.recruiter, title="API Security Engineer", status=JobPosting.STATUS_PUBLISHED)
        self.resume = create_txt_resume(self.candidate)
        parse_resume(self.resume)

    def test_candidate_create_ignores_status_and_recruiter_notes(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.post(
            "/api/applications/",
            {
                "job": self.job.pk,
                "resume": self.resume.pk,
                "status": Application.STATUS_HIRED,
                "recruiter_notes": "Injected private note.",
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 201, response.content)
        application = Application.objects.get(candidate=self.candidate, job=self.job)
        self.assertEqual(application.status, Application.STATUS_APPLIED)
        self.assertEqual(application.recruiter_notes, "")
        self.assertNotIn("recruiter_notes", response.json())
        self.assertTrue(AuditLog.objects.filter(action="api.create.post", object_id=str(application.pk)).exists())

    def test_recruiter_notes_are_hidden_from_candidates_in_api(self):
        application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        Application.objects.filter(pk=application.pk).update(recruiter_notes="Private synthetic note.")

        self.client.force_authenticate(user=self.candidate)
        candidate_response = self.client.get(f"/api/applications/{application.pk}/", HTTP_ACCEPT="application/json")
        self.assertEqual(candidate_response.status_code, 200)
        self.assertNotIn("recruiter_notes", candidate_response.json())

        self.client.force_authenticate(user=self.recruiter)
        recruiter_response = self.client.get(f"/api/applications/{application.pk}/", HTTP_ACCEPT="application/json")
        self.assertEqual(recruiter_response.status_code, 200)
        self.assertEqual(recruiter_response.json()["recruiter_notes"], "Private synthetic note.")
