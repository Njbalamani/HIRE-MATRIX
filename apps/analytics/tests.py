from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.analytics.services import (
    admin_snapshot,
    application_trend,
    build_report_payload,
    candidate_snapshot,
    job_performance,
    pipeline_counts,
    recruiter_metrics,
    recruitment_funnel,
    source_wise_applications,
    time_to_hire,
)
from apps.applications.models import Application, MatchAssessment
from apps.core.models import AuditLog, Report
from apps.interviews.models import InterviewSchedule
from apps.jobs.models import JobPosting
from tests.factories import EMPTY_TEMPLATES, create_company, create_job, create_user

User = get_user_model()


class AnalyticsServiceTests(TestCase):
    def setUp(self):
        self.company = create_company("Analytics Synthetic Co")
        self.other_company = create_company("Analytics Other Co")
        self.recruiter = create_user("analytics.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("analytics.candidate")
        self.second_candidate = create_user("analytics.second.candidate")
        self.hired_candidate = create_user("analytics.hired.candidate")
        self.job = create_job(
            self.company,
            self.recruiter,
            title="Analytics Engineer",
            status=JobPosting.STATUS_PUBLISHED,
            published_at=timezone.now() - timedelta(days=10),
        )
        self.applied = Application.objects.create(candidate=self.candidate, job=self.job, source="portal")
        self.shortlisted = Application.objects.create(
            candidate=self.second_candidate,
            job=self.job,
            source="referral",
            status=Application.STATUS_SHORTLISTED,
        )
        self.hired = Application.objects.create(
            candidate=self.hired_candidate,
            job=self.job,
            source="portal",
            status=Application.STATUS_HIRED,
            status_updated_at=self.job.published_at + timedelta(days=5),
        )
        self.other_job = create_job(self.other_company, title="Other Analytics Role", status=JobPosting.STATUS_PUBLISHED)
        Application.objects.create(candidate=create_user("analytics.other.candidate"), job=self.other_job)

    def test_pipeline_counts_and_funnel_match_synthetic_records(self):
        counts = pipeline_counts(Application.objects.all())
        self.assertEqual(counts["Applied"], 2)
        self.assertEqual(counts["Shortlisted"], 1)
        self.assertEqual(counts["Hired"], 1)
        funnel = recruitment_funnel(Application.objects.all())
        self.assertEqual(funnel[0], {"stage": "Applied", "count": 4})
        self.assertEqual(funnel[1], {"stage": "Shortlisted", "count": 2})
        self.assertEqual(funnel[2], {"stage": "Interviewed", "count": 1})
        self.assertEqual(funnel[4], {"stage": "Hired", "count": 1})

    def test_application_trend_has_requested_days_and_todays_count(self):
        trend = application_trend(Application.objects.all(), days=3)
        self.assertEqual(len(trend), 3)
        self.assertEqual(trend[-1]["date"], timezone.localdate().isoformat())
        today_count = Application.objects.filter(created_at__date=timezone.localdate()).count()
        self.assertEqual(trend[-1]["count"], today_count)

    def test_time_to_hire_uses_only_hired_applications_with_publication_dates(self):
        undated_job = create_job(self.other_company, title="Undated Role")
        Application.objects.create(
            candidate=create_user("analytics.undated.candidate"),
            job=undated_job,
            status=Application.STATUS_HIRED,
            status_updated_at=timezone.now(),
        )
        self.assertEqual(time_to_hire(Application.objects.all()), 5.0)

    def test_source_wise_applications(self):
        rows = {row["source"]: row["total"] for row in source_wise_applications(Application.objects.all())}
        self.assertEqual(rows, {"portal": 3, "referral": 1})

    def test_recruiter_metrics_and_job_performance_are_company_scoped(self):
        metrics = recruiter_metrics(user=self.recruiter)
        self.assertEqual(metrics["active_jobs"], 1)
        self.assertEqual(metrics["total_jobs"], 1)
        self.assertEqual(metrics["total_applications"], 3)
        self.assertEqual(metrics["shortlisted"], 2)
        self.assertEqual(metrics["positions_filled"], 1)
        self.assertEqual(metrics["time_to_hire_days"], 5.0)
        self.assertEqual(recruiter_metrics(company_id=self.company.pk)["total_applications"], 3)

        performance = job_performance(company_id=self.company.pk)
        self.assertEqual(len(performance), 1)
        self.assertEqual(performance[0]["applications"], 3)
        self.assertEqual(performance[0]["hired"], 1)
        self.assertEqual(performance[0]["shortlist_rate"], 66.67)

    def test_candidate_snapshot_uses_only_latest_match_assessments(self):
        MatchAssessment.objects.create(application=self.applied, score=60, is_latest=False)
        MatchAssessment.objects.create(application=self.applied, score=80, is_latest=True)
        InterviewSchedule.objects.create(
            application=self.applied,
            interviewer=self.recruiter,
            scheduled_at=timezone.now() + timedelta(days=1),
        )
        snapshot = candidate_snapshot(self.candidate)
        self.assertEqual(snapshot["application_count"], 1)
        self.assertEqual(snapshot["interview_count"], 1)
        self.assertEqual(snapshot["average_match"], 80.0)
        self.assertEqual(snapshot["resume_count"], 0)

    def test_admin_snapshot_counts_synthetic_records(self):
        Report.objects.create(name="Synthetic report", report_type="pipeline", generated_by=self.recruiter)
        AuditLog.objects.create(action="synthetic.action", actor=self.recruiter)
        snapshot = admin_snapshot()
        self.assertEqual(snapshot["users"], User.objects.count())
        self.assertEqual(snapshot["applications"], Application.objects.count())
        self.assertEqual(snapshot["reports"], Report.objects.count())
        self.assertEqual(snapshot["audit_events"], AuditLog.objects.count())
        self.assertEqual(snapshot["status_distribution"]["Applied"], 2)

    def test_build_report_payload_variants(self):
        pipeline = build_report_payload("pipeline", company_id=self.company.pk)
        self.assertIn("pipeline", pipeline)
        self.assertIn("funnel", pipeline)
        performance = build_report_payload("job_performance", company_id=self.company.pk)
        self.assertIn("jobs", performance)
        trends = build_report_payload("trends", company_id=self.company.pk)
        self.assertIn("trend", trends)
        self.assertIn("sources", trends)
        self.assertIn("time_to_hire_days", build_report_payload("time_to_hire", company_id=self.company.pk))
        overview = build_report_payload("overview", company_id=self.company.pk)
        self.assertIn("metrics", overview)
        self.assertIn("funnel", overview)
        self.assertIn("sources", overview)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class AnalyticsViewTests(TestCase):
    def setUp(self):
        self.company = create_company("Analytics View Synthetic Co")
        self.recruiter = create_user("analytics.view.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.other_recruiter = create_user("analytics.view.other", role=User.ROLE_RECRUITER)
        self.candidate = create_user("analytics.view.candidate")
        self.job = create_job(self.company, self.recruiter, title="View Analytics Role", status=JobPosting.STATUS_PUBLISHED)
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)

    def test_dashboard_context_is_scoped_to_recruiter_company(self):
        other_company = create_company("Analytics View Other Co")
        other_job = create_job(other_company, title="Other View Role", status=JobPosting.STATUS_PUBLISHED)
        Application.objects.create(candidate=create_user("analytics.view.other.candidate"), job=other_job)
        self.client.force_login(self.recruiter)
        response = self.client.get(reverse("analytics:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["metrics"]["total_applications"], 1)
        self.assertEqual(len(response.context["trend"]), 14)
        self.assertIn("pipeline", response.context)

    def test_report_create_persists_payload_parameters_and_audit(self):
        self.client.force_login(self.recruiter)
        response = self.client.post(reverse("analytics:report_create"), {"report_type": "pipeline"})
        report = Report.objects.get(generated_by=self.recruiter)
        self.assertRedirects(response, reverse("analytics:report_detail", args=[report.pk]), fetch_redirect_response=False)
        self.assertEqual(report.report_type, "pipeline")
        self.assertEqual(report.parameters, {"company_id": self.company.pk})
        self.assertIn("pipeline", report.payload)
        self.assertIn("funnel", report.payload)
        self.assertTrue(AuditLog.objects.filter(action="report.generated", object_id=str(report.pk)).exists())

    def test_report_detail_and_json_require_owner_or_admin(self):
        report = Report.objects.create(name="Owned report", report_type="pipeline", generated_by=self.recruiter)
        self.client.force_login(self.recruiter)
        detail = self.client.get(reverse("analytics:report_detail", args=[report.pk]))
        self.assertEqual(detail.status_code, 200)
        as_json = self.client.get(reverse("analytics:report_json", args=[report.pk]))
        self.assertEqual(as_json.status_code, 200)
        self.assertEqual(as_json.json(), report.payload)

        self.client.force_login(self.other_recruiter)
        self.assertEqual(self.client.get(reverse("analytics:report_detail", args=[report.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("analytics:report_json", args=[report.pk])).status_code, 404)

        admin = create_user("analytics.view.admin", role=User.ROLE_ADMIN, is_staff=True)
        self.client.force_login(admin)
        self.assertEqual(self.client.get(reverse("analytics:report_detail", args=[report.pk])).status_code, 200)

    def test_candidate_cannot_access_analytics(self):
        self.client.force_login(self.candidate)
        response = self.client.get(reverse("analytics:dashboard"))
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)


class AnalyticsApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.company = create_company("Analytics API Synthetic Co")
        self.recruiter = create_user("analytics.api.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.other_recruiter = create_user("analytics.api.other", role=User.ROLE_RECRUITER)
        self.candidate = create_user("analytics.api.candidate")

    def test_recruiter_generates_company_scoped_report(self):
        self.client.force_authenticate(user=self.recruiter)
        created = self.client.post(
            "/api/reports/generate/",
            {"report_type": "pipeline"},
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        report = Report.objects.get(generated_by=self.recruiter)
        self.assertEqual(report.parameters, {"company_id": self.company.pk})
        self.assertIn("pipeline", report.payload)
        listing = self.client.get("/api/reports/", HTTP_ACCEPT="application/json")
        self.assertEqual([row["id"] for row in listing.json()["results"]], [report.pk])

        self.client.force_authenticate(user=self.other_recruiter)
        other_listing = self.client.get("/api/reports/", HTTP_ACCEPT="application/json")
        self.assertEqual(other_listing.json()["results"], [])

    def test_candidate_cannot_use_report_api(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.get("/api/reports/", HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 403)
