from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.http import FileResponse, Http404
from django.shortcuts import redirect, render

from apps.analytics.services import admin_snapshot, candidate_snapshot, recruiter_snapshot
from apps.applications.services import recommend_jobs_for_candidate
from apps.core.audit import record_audit
from apps.core.models import AuditLog, Notification
from apps.core.permissions import can_view_resume, role_required


def landing(request):
    if request.user.is_authenticated:
        return redirect(request.user.dashboard_url_name())
    return render(request, "landing.html")


@login_required
def dashboard(request):
    return redirect(request.user.dashboard_url_name())


@role_required("candidate")
def candidate_dashboard(request):
    context = candidate_snapshot(request.user)
    context["recommended_jobs"] = recommend_jobs_for_candidate(request.user, limit=4)
    return render(request, "dashboards/candidate.html", context)


@role_required("recruiter")
def recruiter_dashboard(request):
    context = recruiter_snapshot(request.user)
    context["metrics"] = context
    return render(request, "dashboards/recruiter.html", context)


@role_required("admin")
def admin_dashboard(request):
    context = admin_snapshot()
    context["recent_audit"] = AuditLog.objects.select_related("actor")[:12]
    return render(request, "dashboards/admin.html", context)


@login_required
def notifications(request):
    items = request.user.notifications.select_related("recipient").order_by("-created_at")
    return render(request, "core/notifications.html", {"notifications": items})


@login_required
def notification_read(request, pk):
    notification = Notification.objects.filter(pk=pk, recipient=request.user).first()
    if not notification:
        raise Http404
    notification.mark_read()
    return redirect(notification.url or "core:notifications")


@role_required("candidate")
def privacy_center(request):
    from apps.accounts.models import CandidateProfile

    profile = CandidateProfile.objects.filter(user=request.user).first()
    if request.method == "POST":
        if not profile:
            messages.error(request, "A candidate profile is required for this action.")
            return redirect("core:privacy")
        action = request.POST.get("action")
        if action == "request_deletion":
            profile.data_deletion_requested = True
            profile.save(update_fields=["data_deletion_requested", "updated_at"])
            record_audit(request, "candidate.deletion_requested", profile)
            messages.success(request, "Deletion request recorded. You can cancel it below.")
        elif action == "cancel_deletion":
            profile.data_deletion_requested = False
            profile.save(update_fields=["data_deletion_requested", "updated_at"])
            record_audit(request, "candidate.deletion_cancelled", profile)
            messages.success(request, "Deletion request cancelled.")
        elif action == "delete_now":
            return _delete_candidate_data(request)
        return redirect("core:privacy")

    context = {
        "profile": profile,
        "resume_count": request.user.resumes.count(),
        "application_count": request.user.applications.count(),
    }
    return render(request, "core/privacy.html", context)


def _delete_candidate_data(request):
    from apps.applications.models import Application, MatchAssessment
    from apps.resumes.models import CandidateSkill, Resume, ResumeExtraction

    user = request.user
    with transaction.atomic():
        record_audit(request, "candidate.data_deleted", user, {"scope": "resumes, applications, assessments, feedback"})
        for resume in Resume.objects.filter(candidate=user):
            if resume.file:
                resume.file.delete(save=False)
        ResumeExtraction.objects.filter(resume__candidate=user).delete()
        CandidateSkill.objects.filter(candidate=user).delete()
        MatchAssessment.objects.filter(application__candidate=user).delete()
        Application.objects.filter(candidate=user).delete()
        Resume.objects.filter(candidate=user).delete()
        Notification.objects.filter(recipient=user).delete()
        user.notifications.all().delete()
        user.is_active = False
        user.email = f"deleted-{user.pk}@invalid.local"
        user.username = f"deleted-{user.pk}"
        user.first_name = "Deleted"
        user.last_name = "Candidate"
        user.set_unusable_password()
        user.save()
    messages.success(request, "Your candidate data has been removed and the account deactivated.")
    return redirect("core:landing")


@login_required
def protected_media(request, file_path):
    root = Path(settings.MEDIA_ROOT).resolve()
    target = (root / file_path).resolve()
    if root not in target.parents or not target.is_file():
        raise Http404
    from apps.resumes.models import Resume

    resume = Resume.objects.filter(file=file_path).first()
    if not resume or not can_view_resume(request.user, resume):
        raise Http404
    record_audit(request, "resume.downloaded", resume)
    return FileResponse(target.open("rb"), as_attachment=True, filename=resume.original_name)


def error_403(request, exception):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    return render(request, "errors/500.html", status=500)
