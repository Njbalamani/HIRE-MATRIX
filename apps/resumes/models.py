import uuid

from django.db import models

from apps.accounts.models import User
from apps.core.models import TimeStampedModel
from apps.jobs.models import JobSkill


def resume_upload_path(instance, filename):
    suffix = filename.rsplit(".", 1)[-1].lower() if "." in filename else "txt"
    return f"resumes/{instance.candidate_id}/{uuid.uuid4().hex}.{suffix}"


class Resume(TimeStampedModel):
    STATUS_UPLOADED = "uploaded"
    STATUS_PARSED = "parsed"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = (
        (STATUS_UPLOADED, "Uploaded"),
        (STATUS_PARSED, "Parsed"),
        (STATUS_FAILED, "Parsing failed"),
    )

    candidate = models.ForeignKey(User, on_delete=models.CASCADE, related_name="resumes")
    title = models.CharField(max_length=180)
    file = models.FileField(upload_to=resume_upload_path)
    original_name = models.CharField(max_length=240)
    content_type = models.CharField(max_length=120, blank=True)
    size_bytes = models.PositiveIntegerField(default=0)
    checksum = models.CharField(max_length=64, blank=True)
    raw_text = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_UPLOADED)
    error_message = models.TextField(blank=True)
    parsed_at = models.DateTimeField(null=True, blank=True)
    is_primary = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.title

    def save(self, *args, **kwargs):
        if self.file and not self.original_name:
            self.original_name = self.file.name
        if self.file and not self.size_bytes:
            self.size_bytes = self.file.size
        super().save(*args, **kwargs)
        if self.is_primary:
            Resume.objects.filter(candidate=self.candidate).exclude(pk=self.pk).update(is_primary=False)


class ResumeExtraction(TimeStampedModel):
    resume = models.OneToOneField(Resume, on_delete=models.CASCADE, related_name="extraction")
    skills = models.JSONField(default=list)
    education = models.JSONField(default=list)
    experience = models.JSONField(default=list)
    certifications = models.JSONField(default=list)
    experience_years = models.PositiveIntegerField(default=0)
    summary = models.TextField(blank=True)
    keywords = models.JSONField(default=list)
    confidence = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    manually_corrected = models.BooleanField(default=False)
    corrected_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="corrected_extractions")
    corrected_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]


class CandidateSkill(TimeStampedModel):
    SOURCE_RESUME = "resume"
    SOURCE_MANUAL = "manual"
    SOURCE_CHOICES = ((SOURCE_RESUME, "Resume"), (SOURCE_MANUAL, "Manual"))

    candidate = models.ForeignKey(User, on_delete=models.CASCADE, related_name="candidate_skills")
    skill = models.ForeignKey(JobSkill, on_delete=models.CASCADE, related_name="candidate_skills")
    source = models.CharField(max_length=20, choices=SOURCE_CHOICES, default=SOURCE_MANUAL)
    proficiency = models.CharField(max_length=40, blank=True)
    years_experience = models.DecimalField(max_digits=5, decimal_places=1, default=0)

    class Meta:
        ordering = ["-created_at"]
        unique_together = ("candidate", "skill", "source")

    def __str__(self):
        return f"{self.candidate.display_name}: {self.skill.name}"
