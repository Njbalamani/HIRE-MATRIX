from django.contrib import messages
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render

from apps.core.audit import record_audit
from apps.core.permissions import can_view_resume, role_required
from apps.resumes.forms import CandidateSkillForm, ResumeCorrectionForm, ResumeUploadForm
from apps.resumes.models import CandidateSkill, Resume
from apps.resumes.services import apply_corrections, parse_resume


@role_required("candidate")
def resume_list(request):
    resumes = request.user.resumes.select_related("extraction").order_by("-created_at")
    skills = request.user.candidate_skills.select_related("skill").order_by("skill__name")
    return render(request, "resumes/list.html", {"resumes": resumes, "skills": skills})


@role_required("candidate")
def resume_upload(request):
    if request.method == "POST":
        form = ResumeUploadForm(request.POST, request.FILES)
        if form.is_valid():
            resume = form.save(commit=False)
            resume.candidate = request.user
            resume.original_name = form.cleaned_data["file"].name
            resume.content_type = form.cleaned_data["file"].content_type
            resume.save()
            record_audit(request, "resume.uploaded", resume)
            try:
                parse_resume(resume)
                messages.success(request, "Resume uploaded and parsed. Review the extracted details.")
            except Exception as exc:
                messages.warning(request, f"Resume uploaded but parsing failed: {exc}")
            return redirect("resumes:detail", resume.pk)
    else:
        form = ResumeUploadForm()
    return render(request, "resumes/upload.html", {"form": form})


def resume_detail(request, pk):
    resume = get_object_or_404(Resume.objects.select_related("extraction", "candidate"), pk=pk)
    if not request.user.is_authenticated or not can_view_resume(request.user, resume):
        raise Http404
    return render(request, "resumes/detail.html", {"resume": resume, "extraction": getattr(resume, "extraction", None)})


@role_required("candidate")
def resume_correct(request, pk):
    resume = get_object_or_404(Resume, pk=pk, candidate=request.user)
    extraction = getattr(resume, "extraction", None)
    if not extraction:
        messages.error(request, "This resume has no extraction to correct.")
        return redirect("resumes:detail", resume.pk)
    initial = {
        "skills": ", ".join(extraction.skills),
        "summary": extraction.summary,
        "education": "\n".join(item.get("degree", item.get("detail", "")) for item in extraction.education),
        "experience": "\n".join(item.get("role", item.get("detail", "")) for item in extraction.experience),
        "certifications": "\n".join(item if isinstance(item, str) else item.get("detail", "") for item in extraction.certifications),
    }
    if request.method == "POST":
        form = ResumeCorrectionForm(request.POST)
        if form.is_valid():
            payload = {
                "skills": [item.strip() for item in form.cleaned_data["skills"].split(",") if item.strip()],
                "summary": form.cleaned_data["summary"],
                "education": form.lines_to_records(form.cleaned_data["education"]),
                "experience": form.lines_to_records(form.cleaned_data["experience"]),
                "certifications": form.lines_to_records(form.cleaned_data["certifications"]),
            }
            apply_corrections(extraction, payload, request.user)
            record_audit(request, "resume.corrected", resume)
            messages.success(request, "Extraction corrected and candidate skills updated.")
            return redirect("resumes:detail", resume.pk)
    else:
        form = ResumeCorrectionForm(initial=initial)
    return render(request, "resumes/correct.html", {"form": form, "resume": resume})


@role_required("candidate")
def resume_delete(request, pk):
    resume = get_object_or_404(Resume, pk=pk, candidate=request.user)
    if request.method == "POST":
        record_audit(request, "resume.deleted", resume)
        if resume.file:
            resume.file.delete(save=False)
        resume.delete()
        messages.success(request, "Resume deleted.")
        return redirect("resumes:list")
    return render(request, "resumes/confirm_delete.html", {"resume": resume})


@role_required("candidate")
def skill_add(request):
    if request.method == "POST":
        form = CandidateSkillForm(request.POST)
        if form.is_valid():
            record = form.save(commit=False)
            record.candidate = request.user
            record.source = CandidateSkill.SOURCE_MANUAL
            record.save()
            messages.success(request, "Skill added.")
            return redirect("resumes:list")
    else:
        form = CandidateSkillForm()
    return render(request, "resumes/skill_form.html", {"form": form})


@role_required("candidate")
def skill_delete(request, pk):
    record = get_object_or_404(CandidateSkill, pk=pk, candidate=request.user)
    if request.method == "POST":
        record.delete()
        messages.success(request, "Skill removed.")
    return redirect("resumes:list")
