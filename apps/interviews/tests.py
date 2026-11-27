from datetime import timedelta, timezone as dt_timezone
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.applications.models import Application
from apps.core.models import AuditLog, Notification
from apps.interviews.forms import InterviewFeedbackForm, InterviewScheduleForm
from apps.interviews.models import InterviewFeedback, InterviewSchedule
from apps.jobs.models import JobPosting
from tests.factories import EMPTY_TEMPLATES, create_company, create_job, create_user

User = get_user_model()


def future_datetime():
    return timezone.now() + timedelta(days=1)


class InterviewModelAndFormTests(TestCase):
    def setUp(self):
        self.company = create_company("Interview Form Synthetic Co")
        self.recruiter = create_user("interviews.form.recruiter", role=User.ROLE_RECRUITER)
        self.candidate = create_user("interviews.form.candidate")
        self.job = create_job(self.company, self.recruiter, title="Form Interview Role", status=JobPosting.STATUS_PUBLISHED)
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)

    def test_end_time_uses_duration_minutes(self):
        start = future_datetime()
        schedule = InterviewSchedule.objects.create(application=self.application, scheduled_at=start, duration_minutes=60)
        self.assertEqual(schedule.end_time, start + timedelta(minutes=60))

    def test_schedule_form_limits_applications_and_interviewers(self):
        other_company = create_company("Interview Form Other Co")
        other_job = create_job(other_company, title="Other Form Role")
        other_application = Application.objects.create(candidate=create_user("interviews.form.other"), job=other_job)
        admin = create_user("interviews.form.admin", role=User.ROLE_ADMIN, is_staff=True)
        form = InterviewScheduleForm(applications=Application.objects.filter(job=self.job))
        self.assertIn(self.application, form.fields["application"].queryset)
        self.assertNotIn(other_application, form.fields["application"].queryset)
        self.assertIn(self.recruiter, form.fields["interviewer"].queryset)
        self.assertIn(admin, form.fields["interviewer"].queryset)
        self.assertNotIn(self.candidate, form.fields["interviewer"].queryset)

    def test_feedback_form_validates_rating_range(self):
        invalid = InterviewFeedbackForm(
            data={
                "rating": 0,
                "technical_score": 3,
                "communication_score": 3,
                "recommendation": "hold",
            }
        )
        self.assertFalse(invalid.is_valid())
        self.assertIn("rating", invalid.errors)
        valid = InterviewFeedbackForm(
            data={
                "rating": 5,
                "technical_score": 4,
                "communication_score": 4,
                "recommendation": "proceed",
            }
        )
        self.assertTrue(valid.is_valid(), valid.errors)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class InterviewViewTests(TestCase):
    def setUp(self):
        self.company = create_company("Interview View Synthetic Co")
        self.recruiter = create_user("interviews.view.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.interviewer = create_user("interviews.view.interviewer", role=User.ROLE_RECRUITER)
        self.candidate = create_user("interviews.view.candidate")
        self.job = create_job(self.company, self.recruiter, title="Engineer, Backend", status=JobPosting.STATUS_PUBLISHED)
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)

    def test_schedule_view_updates_application_notifies_and_audits(self):
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("interviews:schedule"),
            {
                "application": self.application.pk,
                "interviewer": self.interviewer.pk,
                "round": "technical",
                "scheduled_at": future_datetime().strftime("%Y-%m-%d %H:%M:%S"),
                "duration_minutes": "60",
                "location": "Room 1",
                "meeting_link": "",
                "notes": "Synthetic interview note.",
            },
        )
        schedule = InterviewSchedule.objects.get(application=self.application)
        self.assertRedirects(response, reverse("interviews:detail", args=[schedule.pk]), fetch_redirect_response=False)
        self.assertEqual(schedule.created_by, self.recruiter)
        self.assertEqual(schedule.status, InterviewSchedule.STATUS_SCHEDULED)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.STATUS_INTERVIEW)
        self.assertTrue(AuditLog.objects.filter(action="interview.scheduled", object_id=str(schedule.pk)).exists())
        self.assertEqual(Notification.objects.filter(kind="interview_scheduled").count(), 2)

    def test_candidate_cannot_schedule_interview(self):
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("interviews:schedule"),
            {
                "application": self.application.pk,
                "round": "screening",
                "scheduled_at": future_datetime().strftime("%Y-%m-%d %H:%M:%S"),
                "duration_minutes": "30",
            },
        )
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)
        self.assertFalse(InterviewSchedule.objects.exists())

    def test_feedback_view_saves_one_feedback_per_interviewer(self):
        schedule = InterviewSchedule.objects.create(
            application=self.application,
            interviewer=self.interviewer,
            scheduled_at=future_datetime(),
        )
        self.client.force_login(self.interviewer)
        first = self.client.post(
            reverse("interviews:feedback", args=[schedule.pk]),
            {
                "rating": 4,
                "technical_score": 4,
                "communication_score": 3,
                "strengths": "Clear synthetic explanation.",
                "concerns": "None recorded.",
                "recommendation": "proceed",
            },
        )
        self.assertRedirects(first, reverse("interviews:detail", args=[schedule.pk]), fetch_redirect_response=False)
        feedback = InterviewFeedback.objects.get(interview=schedule, interviewer=self.interviewer)
        self.assertEqual(feedback.recommendation, "proceed")
        self.assertTrue(AuditLog.objects.filter(action="interview.feedback_submitted", object_id=str(feedback.pk)).exists())

        second = self.client.post(
            reverse("interviews:feedback", args=[schedule.pk]),
            {
                "rating": 5,
                "technical_score": 5,
                "communication_score": 4,
                "recommendation": "proceed",
            },
        )
        self.assertRedirects(second, reverse("interviews:detail", args=[schedule.pk]), fetch_redirect_response=False)
        self.assertEqual(InterviewFeedback.objects.filter(interview=schedule, interviewer=self.interviewer).count(), 1)
        feedback.refresh_from_db()
        self.assertEqual(feedback.rating, 5)

    def test_status_view_updates_and_audits(self):
        schedule = InterviewSchedule.objects.create(application=self.application, scheduled_at=future_datetime())
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("interviews:status", args=[schedule.pk]),
            {"status": InterviewSchedule.STATUS_COMPLETED},
        )
        self.assertRedirects(response, reverse("interviews:detail", args=[schedule.pk]), fetch_redirect_response=False)
        schedule.refresh_from_db()
        self.assertEqual(schedule.status, InterviewSchedule.STATUS_COMPLETED)
        audit = AuditLog.objects.get(action="interview.status_changed")
        self.assertEqual(audit.detail, {"status": InterviewSchedule.STATUS_COMPLETED})

    def test_detail_permissions_for_candidate_interviewer_and_stranger(self):
        schedule = InterviewSchedule.objects.create(
            application=self.application,
            interviewer=self.interviewer,
            scheduled_at=future_datetime(),
        )
        self.client.force_login(self.candidate)
        candidate_response = self.client.get(reverse("interviews:detail", args=[schedule.pk]))
        self.assertEqual(candidate_response.status_code, 200)
        self.assertFalse(candidate_response.context["show_feedback"])
        self.assertEqual(list(candidate_response.context["feedback"]), [])
        self.client.force_login(create_user("interviews.view.stranger"))
        self.assertEqual(self.client.get(reverse("interviews:detail", args=[schedule.pk])).status_code, 404)
        self.client.force_login(self.interviewer)
        interviewer_response = self.client.get(reverse("interviews:detail", args=[schedule.pk]))
        self.assertEqual(interviewer_response.status_code, 200)
        self.assertTrue(interviewer_response.context["show_feedback"])

    def test_ics_download_contains_expected_event_and_escaped_values(self):
        start = future_datetime()
        schedule = InterviewSchedule.objects.create(
            application=self.application,
            interviewer=self.interviewer,
            round="technical",
            scheduled_at=start,
            duration_minutes=45,
            location="Room; 1",
        )
        self.client.force_login(self.candidate)
        with patch("django.utils.timezone.utc", dt_timezone.utc, create=True):
            response = self.client.get(reverse("interviews:ics", args=[schedule.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/calendar"))
        self.assertIn(f"hirematrix-interview-{schedule.pk}.ics", response["Content-Disposition"])
        body = response.content.decode("utf-8")
        self.assertIn("BEGIN:VCALENDAR", body)
        self.assertIn(f"UID:{schedule.pk}@hirematrix.local", body)
        self.assertIn(f"DTSTART:{start.astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')}", body)
        self.assertIn(
            f"DTEND:{(start + timedelta(minutes=45)).astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
            body,
        )
        self.assertIn("Engineer\\, Backend", body)
        self.assertIn("Room\\; 1", body)


class InterviewApiTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.company = create_company("Interview API Synthetic Co")
        self.recruiter = create_user("interviews.api.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.interviewer = create_user("interviews.api.interviewer", role=User.ROLE_RECRUITER)
        self.interviewer.recruiter_profile.company = self.company
        self.interviewer.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("interviews.api.candidate")
        self.job = create_job(self.company, self.recruiter, title="API Interview Role", status=JobPosting.STATUS_PUBLISHED)
        self.application = Application.objects.create(candidate=self.candidate, job=self.job)
        self.schedule = InterviewSchedule.objects.create(
            application=self.application,
            interviewer=self.interviewer,
            scheduled_at=future_datetime(),
        )

    def test_candidate_can_download_calendar_via_api(self):
        self.client.force_authenticate(user=self.candidate)
        with patch("django.utils.timezone.utc", dt_timezone.utc, create=True):
            response = self.client.get(f"/api/interviews/{self.schedule.pk}/calendar/", HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/calendar"))
        self.assertIn(f"UID:{self.schedule.pk}@hirematrix.local", response.content.decode("utf-8"))

    def test_candidate_api_cannot_read_feedback_or_internal_notes(self):
        InterviewSchedule.objects.filter(pk=self.schedule.pk).update(notes="Internal synthetic note.")
        self.client.force_authenticate(user=self.interviewer)
        created = self.client.post(
            "/api/interview-feedback/",
            {
                "interview": self.schedule.pk,
                "rating": 4,
                "technical_score": 4,
                "communication_score": 4,
                "strengths": "Private synthetic strength.",
                "concerns": "Private synthetic concern.",
                "recommendation": "proceed",
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        feedback_id = created.json()["id"]

        self.client.force_authenticate(user=self.candidate)
        schedule_response = self.client.get(f"/api/interviews/{self.schedule.pk}/", HTTP_ACCEPT="application/json")
        self.assertEqual(schedule_response.status_code, 200)
        self.assertNotIn("feedback", schedule_response.json())
        self.assertNotIn("notes", schedule_response.json())

        feedback_list = self.client.get("/api/interview-feedback/", HTTP_ACCEPT="application/json")
        self.assertEqual(feedback_list.json()["results"], [])
        feedback_detail = self.client.get(f"/api/interview-feedback/{feedback_id}/", HTTP_ACCEPT="application/json")
        self.assertEqual(feedback_detail.status_code, 404)

    def test_feedback_api_restricts_creation_to_participants(self):
        self.client.force_authenticate(user=self.interviewer)
        created = self.client.post(
            "/api/interview-feedback/",
            {
                "interview": self.schedule.pk,
                "rating": 4,
                "technical_score": 4,
                "communication_score": 4,
                "recommendation": "proceed",
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        self.assertEqual(InterviewFeedback.objects.get(interview=self.schedule).interviewer, self.interviewer)

        self.client.force_authenticate(user=create_user("interviews.api.stranger"))
        denied = self.client.post(
            "/api/interview-feedback/",
            {
                "interview": self.schedule.pk,
                "rating": 3,
                "technical_score": 3,
                "communication_score": 3,
                "recommendation": "hold",
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(denied.status_code, 403)

    def test_candidate_cannot_schedule_via_api(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.post(
            "/api/interviews/",
            {
                "application": self.application.pk,
                "round": "screening",
                "scheduled_at": future_datetime().isoformat(),
                "duration_minutes": 30,
            },
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 403)
