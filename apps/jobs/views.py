from django.contrib import messages
from django.db.models import Q
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.accounts.models import Company
from apps.core.audit import record_audit
from apps.core.permissions import can_manage_job, is_admin, role_required
from apps.jobs.forms import JobPostingForm, JobSearchForm
from apps.jobs.models import JobPosting, JobRequirement, JobSkill


def job_list(request):
    jobs = JobPosting.objects.select_related("company").prefetch_related("requirements__skill")
    form = JobSearchForm(request.GET or None)
    if request.user.is_authenticated and (is_admin(request.user) or request.user.role == request.user.ROLE_RECRUITER):
        jobs = jobs.filter(company=getattr(getattr(request.user, "recruiter_profile", None), "company", None)) if not is_admin(request.user) else jobs
    else:
        jobs = jobs.filter(status=JobPosting.STATUS_PUBLISHED)

    if form.is_valid():
        data = form.cleaned_data
        if data.get("query"):
            jobs = jobs.filter(Q(title__icontains=data["query"]) | Q(description__icontains=data["query"]))
        if data.get("location"):
            jobs = jobs.filter(location__icontains=data["location"])
        if data.get("employment_type"):
            jobs = jobs.filter(employment_type=data["employment_type"])
        if data.get("work_mode"):
            jobs = jobs.filter(work_mode=data["work_mode"])
        if data.get("skill"):
            jobs = jobs.filter(requirements__skill__name__icontains=data["skill"]).distinct()

    return render(request, "jobs/list.html", {"jobs": jobs, "form": form})


def job_detail(request, slug):
    job = get_object_or_404(JobPosting.objects.select_related("company").prefetch_related("requirements__skill"), slug=slug)
    allowed = job.status == JobPosting.STATUS_PUBLISHED or (request.user.is_authenticated and can_manage_job(request.user, job))
    if not allowed:
        raise Http404
    if job.status == JobPosting.STATUS_PUBLISHED:
        JobPosting.objects.filter(pk=job.pk).update(views_count=job.views_count + 1)
    applied = False
    if request.user.is_authenticated and request.user.role == request.user.ROLE_CANDIDATE:
        applied = request.user.applications.filter(job=job).exists()
    return render(request, "jobs/detail.html", {"job": job, "applied": applied})


@role_required("recruiter")
def job_create(request):
    company = getattr(getattr(request.user, "recruiter_profile", None), "company", None)
    if not company:
        messages.error(request, "Create your company profile before publishing a role.")
        return redirect("accounts:company_create")
    if request.method == "POST":
        form = JobPostingForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.company = company or Company.objects.first()
            job.recruiter = request.user
            form.instance = job
            job = form.save()
            record_audit(request, "job.created", job)
            messages.success(request, "Job posting created.")
            return redirect("jobs:detail", job.slug)
    else:
        form = JobPostingForm()
    return render(request, "jobs/form.html", {"form": form, "title": "Create job posting"})


@role_required("recruiter")
def job_edit(request, slug):
    job = get_object_or_404(JobPosting, slug=slug)
    if not can_manage_job(request.user, job):
        raise Http404
    initial = {"skills": list(job.requirements.values_list("skill_id", flat=True))}
    if request.method == "POST":
        form = JobPostingForm(request.POST, instance=job, initial=initial)
        if form.is_valid():
            form.save()
            record_audit(request, "job.updated", job)
            messages.success(request, "Job posting updated.")
            return redirect("jobs:detail", job.slug)
    else:
        form = JobPostingForm(instance=job, initial=initial)
    return render(request, "jobs/form.html", {"form": form, "title": "Edit job posting", "job": job})


@role_required("recruiter")
def job_status(request, slug, status):
    job = get_object_or_404(JobPosting, slug=slug)
    if not can_manage_job(request.user, job):
        raise Http404
    if status not in {JobPosting.STATUS_PUBLISHED, JobPosting.STATUS_CLOSED, JobPosting.STATUS_DRAFT}:
        raise Http404
    job.status = status
    job.save(update_fields=["status", "published_at", "updated_at"])
    record_audit(request, f"job.{status}", job)
    messages.success(request, f"Job marked {status}.")
    return redirect("jobs:detail", job.slug)
