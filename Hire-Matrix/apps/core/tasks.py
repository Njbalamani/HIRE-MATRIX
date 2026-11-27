from datetime import timedelta

from celery import shared_task
from django.conf import settings
from django.core.mail import send_mail
from django.utils import timezone

from apps.core.models import Notification


@shared_task
def send_notification_email(notification_id, recipient_email):
    notification = Notification.objects.select_related("recipient").filter(pk=notification_id).first()
    if not notification:
        return False
    send_mail(
        subject=notification.title,
        message=notification.body,
        from_email=settings.DEFAULT_FROM_EMAIL,
        recipient_list=[recipient_email],
        fail_silently=True,
    )
    return True


@shared_task
def reparse_resume_task(resume_id):
    from apps.resumes.models import Resume
    from apps.resumes.services import parse_resume

    resume = Resume.objects.filter(pk=resume_id).first()
    if not resume:
        return False
    parse_resume(resume)
    return True


@shared_task
def refresh_match_assessment_task(application_id):
    from apps.applications.models import Application
    from apps.applications.services import build_assessment_payload, save_assessment

    application = Application.objects.select_related("candidate", "job", "resume").filter(pk=application_id).first()
    if not application:
        return False
    save_assessment(application, build_assessment_payload(application))
    return True


@shared_task
def send_interview_reminders():
    from apps.interviews.models import InterviewSchedule

    start = timezone.now()
    end = start + timedelta(hours=24)
    schedules = InterviewSchedule.objects.select_related("application__candidate", "interviewer", "application__job").filter(
        status="scheduled", scheduled_at__range=(start, end)
    )
    sent = 0
    for schedule in schedules:
        title = f"Interview reminder: {schedule.application.job.title}"
        body = f"Your interview is scheduled for {schedule.scheduled_at:%Y-%m-%d %H:%M} ({schedule.round} round)."
        recipients = {
            schedule.application.candidate_id: schedule.application.candidate,
            schedule.interviewer_id: schedule.interviewer,
        }
        for recipient in recipients.values():
            if not recipient:
                continue
            from apps.core.services import create_notification

            create_notification(recipient, title, body, "/interviews/", "interview_reminder")
            sent += 1
    return sent


@shared_task
def generate_report_task(report_id, company_id=None):
    from apps.analytics.services import build_report_payload
    from apps.core.models import Report

    report = Report.objects.select_related("generated_by").filter(pk=report_id).first()
    if not report:
        return False
    generated_by = report.generated_by
    scope_user = generated_by if generated_by and not (generated_by.is_superuser or generated_by.role == generated_by.ROLE_ADMIN) else None
    report.payload = build_report_payload(report.report_type, company_id=company_id, user=scope_user)
    report.save(update_fields=["payload", "updated_at"])
    return True
