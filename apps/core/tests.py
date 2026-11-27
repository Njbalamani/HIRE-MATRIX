from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.http import HttpResponse
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient

from apps.applications.models import Application
from apps.core.audit import get_current_ip, record_audit, set_current_ip
from apps.core.middleware import RequestContextMiddleware
from apps.core.models import AuditLog, Notification, Report
from apps.core.permissions import (
    can_manage_job,
    can_view_application,
    can_view_interview,
    can_view_report,
    can_view_resume,
    is_admin,
    is_candidate,
    is_recruiter,
    user_company,
)
from apps.core.services import create_notification
from apps.core.tasks import send_interview_reminders, send_notification_email
from apps.interviews.models import InterviewSchedule
from apps.jobs.models import JobPosting
from tests.factories import EMPTY_TEMPLATES, TemporaryMediaTestCase, create_company, create_job, create_txt_resume, create_user

User = get_user_model()


class PermissionHelperTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.company = create_company("Permissions Synthetic Co")
        self.other_company = create_company("Permissions Other Co")
        self.recruiter = create_user("permissions.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.peer = create_user("permissions.peer", role=User.ROLE_RECRUITER)
        self.peer.recruiter_profile.company = self.company
        self.peer.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.other_recruiter = create_user("permissions.other", role=User.ROLE_RECRUITER)
        self.other_recruiter.recruiter_profile.company = self.other_company
        self.other_recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("permissions.candidate")
        self.admin = create_user("permissions.admin", role=User.ROLE_ADMIN, is_staff=True)
        self.superuser = create_user("permissions.superuser", is_superuser=True, is_staff=True)
        self.job = create_job(
            self.company,
            self.recruiter,
            title="Permissions Backend Engineer",
            status=JobPosting.STATUS_PUBLISHED,
        )
        self.resume = create_txt_resume(self.candidate)
        self.application = Application.objects.create(candidate=self.candidate, job=self.job, resume=self.resume)
        self.schedule = InterviewSchedule.objects.create(
            application=self.application,
            interviewer=self.recruiter,
            scheduled_at=timezone.now() + timedelta(days=1),
        )
        self.report = Report.objects.create(name="Permissions synthetic report", report_type="pipeline", generated_by=self.recruiter)

    def test_role_predicates(self):
        self.assertTrue(is_candidate(self.candidate))
        self.assertTrue(is_recruiter(self.recruiter))
        self.assertTrue(is_recruiter(self.admin))
        self.assertTrue(is_admin(self.superuser))
        self.assertFalse(is_recruiter(self.candidate))
        self.assertFalse(is_admin(self.candidate))

    def test_user_company_and_job_management(self):
        self.assertEqual(user_company(self.recruiter), self.company)
        self.assertTrue(can_manage_job(self.recruiter, self.job))
        self.assertTrue(can_manage_job(self.peer, self.job))
        self.assertTrue(can_manage_job(self.admin, self.job))
        self.assertTrue(can_manage_job(self.superuser, self.job))
        self.assertFalse(can_manage_job(self.other_recruiter, self.job))
        self.assertFalse(can_manage_job(self.candidate, self.job))

    def test_resume_visibility_requires_ownership_or_hiring_relationship(self):
        self.assertTrue(can_view_resume(self.candidate, self.resume))
        self.assertTrue(can_view_resume(self.admin, self.resume))
        self.assertTrue(can_view_resume(self.recruiter, self.resume))
        self.assertTrue(can_view_resume(self.peer, self.resume))
        self.assertFalse(can_view_resume(self.other_recruiter, self.resume))
        self.assertFalse(can_view_resume(create_user("permissions.stranger"), self.resume))

    def test_application_visibility(self):
        self.assertTrue(can_view_application(self.candidate, self.application))
        self.assertTrue(can_view_application(self.recruiter, self.application))
        self.assertTrue(can_view_application(self.peer, self.application))
        self.assertTrue(can_view_application(self.admin, self.application))
        self.assertFalse(can_view_application(self.other_recruiter, self.application))

    def test_interview_visibility_includes_interviewer(self):
        interviewer_only = create_user("permissions.interviewer")
        self.schedule.interviewer = interviewer_only
        self.schedule.save(update_fields=["interviewer", "updated_at"])
        self.assertTrue(can_view_interview(interviewer_only, self.schedule))
        self.assertTrue(can_view_interview(self.candidate, self.schedule))
        self.assertTrue(can_view_interview(self.recruiter, self.schedule))
        self.assertFalse(can_view_interview(self.other_recruiter, self.schedule))

    def test_report_visibility(self):
        stranger = create_user("permissions.report.stranger")
        self.assertTrue(can_view_report(self.recruiter, self.report))
        self.assertTrue(can_view_report(self.admin, self.report))
        self.assertFalse(can_view_report(stranger, self.report))
        self.report.is_public = True
        self.report.save(update_fields=["is_public", "updated_at"])
        self.assertTrue(can_view_report(stranger, self.report))


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class RoleRequiredViewTests(TestCase):
    def test_admin_may_access_recruiter_only_company_creation(self):
        admin = create_user("rbac.admin", role=User.ROLE_ADMIN, is_staff=True)
        self.client.force_login(admin)
        response = self.client.get(reverse("accounts:company_create"))
        self.assertEqual(response.status_code, 200)

    def test_candidate_is_redirected_from_recruiter_only_view(self):
        candidate = create_user("rbac.candidate")
        self.client.force_login(candidate)
        response = self.client.get(reverse("accounts:company_create"))
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)

    def test_candidate_is_redirected_from_admin_only_view(self):
        candidate = create_user("rbac.candidate.admin")
        self.client.force_login(candidate)
        response = self.client.get(reverse("accounts:user_management"))
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)


class ApiRbacTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.candidate = create_user("api.rbac.candidate")
        self.admin = create_user("api.rbac.admin", role=User.ROLE_ADMIN, is_staff=True)

    def test_unauthenticated_api_access_is_denied(self):
        response = self.client.get("/api/users/", HTTP_ACCEPT="application/json")
        self.assertIn(response.status_code, (401, 403))

    def test_candidate_can_read_self_but_not_user_list(self):
        self.client.force_authenticate(user=self.candidate)
        denied = self.client.get("/api/users/", HTTP_ACCEPT="application/json")
        self.assertEqual(denied.status_code, 403)
        mine = self.client.get("/api/users/me/", HTTP_ACCEPT="application/json")
        self.assertEqual(mine.status_code, 200)
        self.assertEqual(mine.json()["username"], self.candidate.username)

    def test_admin_can_list_users(self):
        self.client.force_authenticate(user=self.admin)
        response = self.client.get("/api/users/", HTTP_ACCEPT="application/json")
        self.assertEqual(response.status_code, 200)
        self.assertIn(self.candidate.username, [row["username"] for row in response.json()["results"]])


class AuditLogTests(TestCase):
    def test_record_audit_captures_actor_instance_detail_and_ip(self):
        user = create_user("audit.actor")
        job = create_job(create_company("Audit Synthetic Co"), user)
        request = RequestFactory().post("/somewhere/", {}, REMOTE_ADDR="203.0.113.7")
        request.user = user
        log = record_audit(request, "job.created", job, {"source": "test"})
        self.assertEqual(log.actor, user)
        self.assertEqual(log.action, "job.created")
        self.assertEqual(log.model_name, "JobPosting")
        self.assertEqual(log.object_id, str(job.pk))
        self.assertEqual(log.detail, {"source": "test"})
        self.assertEqual(log.ip_address, "203.0.113.7")

    def test_record_audit_with_anonymous_actor(self):
        request = RequestFactory().get("/somewhere/")
        request.user = AnonymousUser()
        log = record_audit(request, "anonymous.action")
        self.assertIsNone(log.actor)
        self.assertEqual(log.detail, {})

    def test_login_signal_records_audit(self):
        user = create_user("audit.login")
        response = self.client.post(
            reverse("accounts:login"),
            {"username": user.username, "password": "SyntheticPassw0rd!"},
        )
        self.assertRedirects(response, reverse("core:dashboard"), fetch_redirect_response=False)
        log = AuditLog.objects.get(action="user.login")
        self.assertEqual(log.actor, user)
        self.assertEqual(log.detail, {"username": user.username})

    def test_request_context_middleware_sets_current_ip(self):
        self.addCleanup(lambda: set_current_ip(None))
        set_current_ip(None)
        request = RequestFactory().get("/somewhere/", REMOTE_ADDR="198.51.100.4")
        response = RequestContextMiddleware(lambda req: HttpResponse("ok"))(request)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(get_current_ip(), "198.51.100.4")


class NotificationTests(TestCase):
    def test_create_notification_and_mark_read(self):
        recipient = create_user("notification.owner")
        with patch("apps.core.services._queue_email") as queued:
            notification = create_notification(
                recipient,
                "Synthetic title",
                "Synthetic body",
                "/interviews/",
                "application_status",
                email=False,
            )
        queued.assert_not_called()
        self.assertEqual(notification.recipient, recipient)
        self.assertFalse(notification.is_read)
        notification.mark_read()
        notification.refresh_from_db()
        self.assertTrue(notification.is_read)
        self.assertIsNotNone(notification.read_at)
        read_at = notification.read_at
        notification.mark_read()
        notification.refresh_from_db()
        self.assertEqual(notification.read_at, read_at)

    def test_notification_read_view_requires_owner(self):
        recipient = create_user("notification.reader")
        stranger = create_user("notification.stranger")
        notification = create_notification(recipient, "Read me", url="/interviews/", email=False)
        self.client.force_login(recipient)
        response = self.client.get(reverse("core:notification_read", args=[notification.pk]))
        self.assertRedirects(response, "/interviews/", fetch_redirect_response=False)
        self.client.force_login(stranger)
        self.assertEqual(self.client.get(reverse("core:notification_read", args=[notification.pk])).status_code, 404)

    def test_email_callback_is_queued_on_commit(self):
        recipient = create_user("notification.email")
        with patch("apps.core.services._queue_email") as queued:
            with self.captureOnCommitCallbacks(execute=True):
                notification = create_notification(recipient, "Queued title", "Queued body", email=True)
        queued.assert_called_once_with(notification.pk, recipient.email)

    @override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
    def test_send_notification_email_task_uses_locmem_backend(self):
        mail.outbox.clear()
        recipient = create_user("notification.task")
        notification = create_notification(recipient, "Task title", "Task body", email=False)
        self.assertTrue(send_notification_email(notification.pk, recipient.email))
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].subject, "Task title")
        self.assertEqual(mail.outbox[0].to, [recipient.email])
        self.assertFalse(send_notification_email(notification.pk + 1000, recipient.email))

    def test_interview_reminders_task_creates_notifications_for_participants(self):
        company = create_company("Reminder Synthetic Co")
        recruiter = create_user("reminder.recruiter", role=User.ROLE_RECRUITER)
        recruiter.recruiter_profile.company = company
        recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        candidate = create_user("reminder.candidate")
        job = create_job(company, recruiter, title="Reminder Engineer", status=JobPosting.STATUS_PUBLISHED)
        application = Application.objects.create(candidate=candidate, job=job)
        interviewer = create_user("reminder.interviewer", role=User.ROLE_RECRUITER)
        InterviewSchedule.objects.create(
            application=application,
            interviewer=interviewer,
            scheduled_at=timezone.now() + timedelta(hours=2),
        )
        with patch("apps.core.services._queue_email") as queued:
            with self.captureOnCommitCallbacks(execute=True):
                sent = send_interview_reminders()
        self.assertEqual(sent, 2)
        self.assertEqual(Notification.objects.filter(kind="interview_reminder").count(), 2)
        self.assertEqual(queued.call_count, 2)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class CoreViewTests(TestCase):
    def test_landing_and_dashboard_redirect_by_role(self):
        anonymous = self.client.get(reverse("core:landing"))
        self.assertEqual(anonymous.status_code, 200)
        for user, expected in (
            (create_user("core.view.candidate"), "core:candidate_dashboard"),
            (create_user("core.view.recruiter", role=User.ROLE_RECRUITER), "core:recruiter_dashboard"),
            (create_user("core.view.admin", role=User.ROLE_ADMIN, is_staff=True), "core:admin_dashboard"),
        ):
            self.client.force_login(user)
            landing = self.client.get(reverse("core:landing"))
            self.assertRedirects(landing, reverse(expected), fetch_redirect_response=False)
            dashboard = self.client.get(reverse("core:dashboard"))
            self.assertRedirects(dashboard, reverse(expected), fetch_redirect_response=False)
            self.client.logout()

    def test_role_dashboards_return_expected_context(self):
        candidate = create_user("core.dashboard.candidate")
        self.client.force_login(candidate)
        candidate_view = self.client.get(reverse("core:candidate_dashboard"))
        self.assertEqual(candidate_view.status_code, 200)
        self.assertEqual(candidate_view.context["application_count"], 0)
        self.assertEqual(candidate_view.context["average_match"], 0.0)
        self.client.logout()

        recruiter = create_user("core.dashboard.recruiter", role=User.ROLE_RECRUITER)
        self.client.force_login(recruiter)
        recruiter_view = self.client.get(reverse("core:recruiter_dashboard"))
        self.assertEqual(recruiter_view.status_code, 200)
        self.assertIn("metrics", recruiter_view.context)
        self.assertIn("funnel", recruiter_view.context)
        self.client.logout()

        admin = create_user("core.dashboard.admin", role=User.ROLE_ADMIN, is_staff=True)
        self.client.force_login(admin)
        admin_view = self.client.get(reverse("core:admin_dashboard"))
        self.assertEqual(admin_view.status_code, 200)
        self.assertIn("users", admin_view.context)
        self.assertIn("recent_audit", admin_view.context)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class ProtectedMediaTests(TemporaryMediaTestCase):
    def test_owner_can_download_and_other_candidate_cannot(self):
        candidate = create_user("media.owner")
        resume = create_txt_resume(candidate)
        self.client.force_login(candidate)
        response = self.client.get(reverse("core:protected_media", args=[resume.file.name]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        response.close()
        self.assertTrue(AuditLog.objects.filter(action="resume.downloaded", object_id=str(resume.pk)).exists())
        self.client.force_login(create_user("media.stranger"))
        denied = self.client.get(reverse("core:protected_media", args=[resume.file.name]))
        self.assertEqual(denied.status_code, 404)
