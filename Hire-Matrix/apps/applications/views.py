from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.applications.forms import ApplicationForm, ApplicationStatusForm
from apps.applications.models import Application
from apps.applications.services import build_assessment_payload, build_payload, recommend_jobs_for_candidate, save_assessment
from apps.core.audit import record_audit
from apps.core.permissions import can_manage_job, can_view_application, is_admin, is_recruiter, role_required
from apps.core.services import create_notification
from apps.jobs.models import JobPosting


@role_required("candidate")
def apply(request, slug):
    job = get_object_or_404(JobPosting, slug=slug, status=JobPosting.STATUS_PUBLISHED)
    existing = Application.objects.filter(candidate=request.user, job=job).first()
    if existing:
        messages.info(request, "You have already applied for this role.")
        return redirect("applications:detail", existing.pk)

    form = ApplicationForm(request.POST or None, request.FILES or None, candidate=request.user)
    match_preview = build_payload(request.user, job, request.user.resumes.filter(is_primary=True).first())
    if request.method == "POST" and form.is_valid():
        application = form.save(commit=False)
        application.candidate = request.user
        application.job = job
        application.source = "portal"
        application.save()
        save_assessment(application, build_assessment_payload(application))
        record_audit(request, "application.submitted", application)
        if job.recruiter:
            create_notification(
                job.recruiter,
                "New application received",
                f"{request.user.display_name} applied for {job.title}.",
                f"/applications/{application.pk}/",
                "new_application",
            )
        messages.success(request, "Application submitted with an explainable match review.")
        return redirect("applications:detail", application.pk)

    return render(request, "applications/apply.html", {"job": job, "form": form, "match_preview": match_preview})


@role_required("candidate")
def candidate_applications(request):
    applications = (
        Application.objects.filter(candidate=request.user)
        .select_related("job__company", "resume")
        .prefetch_related("assessments")
        .order_by("-created_at")
    )
    return render(request, "applications/candidate_list.html", {"applications": applications})


@role_required("recruiter")
def recruiter_applications(request):
    if is_admin(request.user):
        applications = Application.objects.all()
    else:
        company = getattr(getattr(request.user, "recruiter_profile", None), "company", None)
        applications = Application.objects.filter(Q(job__recruiter=request.user) | Q(job__company=company))
    applications = applications.select_related("candidate", "job", "resume").prefetch_related("assessments").order_by("-created_at")
    status = request.GET.get("status", "").strip()
    query = request.GET.get("q", "").strip()
    if status:
        applications = applications.filter(status=status)
    if query:
        applications = applications.filter(Q(candidate__username__icontains=query) | Q(job__title__icontains=query))
    return render(
        request,
        "applications/recruiter_list.html",
        {"applications": applications, "statuses": Application.STATUS_CHOICES, "status": status, "query": query},
    )


def application_detail(request, pk):
    application = get_object_or_404(
        Application.objects.select_related("candidate", "job__company", "resume").prefetch_related("assessments", "interviews"),
        pk=pk,
    )
    if not request.user.is_authenticated or not can_view_application(request.user, application):
        raise Http404
    latest = application.assessments.filter(is_latest=True).first()
    status_form = None
    if is_recruiter(request.user) and can_manage_job(request.user, application.job):
        status_form = ApplicationStatusForm(instance=application)
    return render(request, "applications/detail.html", {"application": application, "match": latest, "status_form": status_form})


@role_required("recruiter")
def application_status(request, pk):
    application = get_object_or_404(Application.objects.select_related("job", "candidate"), pk=pk)
    if not can_manage_job(request.user, application.job):
        raise Http404
    if request.method == "POST":
        previous = application.status
        form = ApplicationStatusForm(request.POST, instance=application)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.mark_status(updated.status, save=False)
            updated.save(update_fields=["status", "status_updated_at", "recruiter_notes", "updated_at"])
            record_audit(request, "application.status_changed", application, {"from": previous, "to": updated.status})
            create_notification(
                application.candidate,
                "Application status updated",
                f"Your application for {application.job.title} is now {updated.get_status_display()}.",
                f"/applications/{application.pk}/",
                "application_status",
            )
            messages.success(request, "Application status updated.")
    return redirect("applications:detail", application.pk)


def match_detail(request, pk):
    application = get_object_or_404(Application.objects.select_related("candidate", "job"), pk=pk)
    if not request.user.is_authenticated or not can_view_application(request.user, application):
        raise Http404
    assessment = application.assessments.filter(is_latest=True).first()
    if not assessment:
        raise Http404
    return render(request, "applications/match_detail.html", {"application": application, "assessment": assessment})


@role_required("candidate")
def recommendations(request):
    return render(request, "applications/recommendations.html", {"recommendations": recommend_jobs_for_candidate(request.user, limit=10)})
