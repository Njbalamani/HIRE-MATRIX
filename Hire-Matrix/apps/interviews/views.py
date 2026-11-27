from datetime import timezone as dt_timezone

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Q
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.applications.models import Application
from apps.core.audit import record_audit
from apps.core.permissions import (
    can_manage_job,
    can_view_interview,
    can_view_interview_feedback,
    is_admin,
    is_recruiter,
    role_required,
)
from apps.core.services import create_notification
from apps.interviews.forms import InterviewScheduleForm, InterviewFeedbackForm
from apps.interviews.models import InterviewFeedback, InterviewSchedule


def managed_applications(user):
    if is_admin(user):
        return Application.objects.all()
    company = getattr(getattr(user, "recruiter_profile", None), "company", None)
    return Application.objects.filter(Q(job__recruiter=user) | Q(job__company=company))


@login_required
def interview_list(request):

    if request.user.role == request.user.ROLE_CANDIDATE:
        schedules = InterviewSchedule.objects.filter(application__candidate=request.user)
    elif is_recruiter(request.user):
        schedules = InterviewSchedule.objects.filter(application__in=managed_applications(request.user))
    else:
        schedules = InterviewSchedule.objects.all()
    schedules = schedules.select_related("application__job", "application__candidate", "interviewer").order_by("scheduled_at")
    return render(request, "interviews/list.html", {"interviews": schedules})


@role_required("recruiter")
def interview_schedule(request):
    applications = managed_applications(request.user).select_related("job", "candidate")
    if request.method == "POST":
        form = InterviewScheduleForm(request.POST, applications=applications)
        if form.is_valid():
            schedule = form.save(commit=False)
            if timezone.is_naive(schedule.scheduled_at):
                schedule.scheduled_at = timezone.make_aware(schedule.scheduled_at, timezone.get_current_timezone())
            schedule.created_by = request.user
            schedule.save()
            schedule.application.mark_status(Application.STATUS_INTERVIEW)
            record_audit(request, "interview.scheduled", schedule)
            recipients = [schedule.application.candidate]
            if schedule.interviewer:
                recipients.append(schedule.interviewer)
            for recipient in recipients:
                create_notification(
                    recipient,
                    "Interview scheduled",
                    f"{schedule.round.title()} interview for {schedule.application.job.title} on {schedule.scheduled_at:%d %b %Y %H:%M}.",
                    f"/interviews/{schedule.pk}/",
                    "interview_scheduled",
                )
            messages.success(request, "Interview scheduled and notifications created.")
            return redirect("interviews:detail", schedule.pk)
    else:
        form = InterviewScheduleForm(applications=applications)
    return render(request, "interviews/form.html", {"form": form})


def interview_detail(request, pk):
    schedule = get_object_or_404(
        InterviewSchedule.objects.select_related("application__job", "application__candidate", "interviewer"),
        pk=pk,
    )
    if not request.user.is_authenticated or not can_view_interview(request.user, schedule):
        raise Http404
    show_feedback = can_view_interview_feedback(request.user, schedule)
    feedback = schedule.feedback.select_related("interviewer").order_by("-submitted_at") if show_feedback else InterviewFeedback.objects.none()
    return render(
        request,
        "interviews/detail.html",
        {"interview": schedule, "feedback": feedback, "show_feedback": show_feedback},
    )


@role_required("recruiter")
def interview_feedback(request, pk):
    schedule = get_object_or_404(InterviewSchedule.objects.select_related("application__job", "application__candidate"), pk=pk)
    if not can_view_interview(request.user, schedule):
        raise Http404
    existing = InterviewFeedback.objects.filter(interview=schedule, interviewer=request.user).first()
    if request.method == "POST":
        form = InterviewFeedbackForm(request.POST, instance=existing)
        if form.is_valid():
            feedback = form.save(commit=False)
            feedback.interview = schedule
            feedback.interviewer = request.user
            feedback.save()
            record_audit(request, "interview.feedback_submitted", feedback)
            messages.success(request, "Interview feedback saved.")
            return redirect("interviews:detail", schedule.pk)
    else:
        form = InterviewFeedbackForm(instance=existing)
    return render(request, "interviews/feedback.html", {"form": form, "interview": schedule})


@role_required("recruiter")
def interview_status(request, pk):
    schedule = get_object_or_404(InterviewSchedule.objects.select_related("application__job"), pk=pk)
    if not can_manage_job(request.user, schedule.application.job):
        raise Http404
    status = request.POST.get("status")
    if status in dict(InterviewSchedule.STATUS_CHOICES):
        schedule.status = status
        schedule.save(update_fields=["status", "updated_at"])
        record_audit(request, "interview.status_changed", schedule, {"status": status})
        messages.success(request, "Interview status updated.")
    return redirect("interviews:detail", schedule.pk)


def interview_ics(request, pk):
    schedule = get_object_or_404(InterviewSchedule.objects.select_related("application__job", "application__candidate"), pk=pk)
    if not request.user.is_authenticated or not can_view_interview(request.user, schedule):
        raise Http404

    def escape(value):
        return str(value or "").replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    start = schedule.scheduled_at.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    end = schedule.end_time.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//HireMatrix//Interview Schedule//EN",
        "CALSCALE:GREGORIAN",
        "BEGIN:VEVENT",
        f"UID:{schedule.pk}@hirematrix.local",
        f"DTSTAMP:{timezone.now().astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        f"DTSTART:{start}",
        f"DTEND:{end}",
        f"SUMMARY:{escape(schedule.round.title())} interview - {escape(schedule.application.job.title)}",
        f"DESCRIPTION:{escape(f'Candidate: {schedule.application.candidate.display_name}')}",
        f"LOCATION:{escape(schedule.location or schedule.meeting_link)}",
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    response = HttpResponse("\r\n".join(lines), content_type="text/calendar; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="hirematrix-interview-{schedule.pk}.ics"'
    return response
