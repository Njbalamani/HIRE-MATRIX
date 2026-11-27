from django.db import models
from django.utils import timezone

from apps.accounts.models import User
from apps.core.models import TimeStampedModel
from apps.jobs.models import JobPosting
from apps.resumes.models import Resume


class Application(TimeStampedModel):
    STATUS_APPLIED = "applied"
    STATUS_SCREENING = "screening"
    STATUS_SHORTLISTED = "shortlisted"
    STATUS_INTERVIEW = "interview"
    STATUS_OFFER = "offer"
    STATUS_HIRED = "hired"
    STATUS_REJECTED = "rejected"
    STATUS_WITHDRAWN = "withdrawn"
    STATUS_CHOICES = (
        (STATUS_APPLIED, "Applied"),
        (STATUS_SCREENING, "Screening"),
        (STATUS_SHORTLISTED, "Shortlisted"),
        (STATUS_INTERVIEW, "Interview"),
        (STATUS_OFFER, "Offer"),
        (STATUS_HIRED, "Hired"),
        (STATUS_REJECTED, "Rejected"),
        (STATUS_WITHDRAWN, "Withdrawn"),
    )

    candidate = models.ForeignKey(User, on_delete=models.CASCADE, related_name="applications")
    job = models.ForeignKey(JobPosting, on_delete=models.CASCADE, related_name="applications")
    resume = models.ForeignKey(Resume, null=True, blank=True, on_delete=models.SET_NULL, related_name="applications")
    cover_letter = models.TextField(blank=True)
    source = models.CharField(max_length=80, default="portal")
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_APPLIED)
    status_updated_at = models.DateTimeField(default=timezone.now)
    recruiter_notes = models.TextField(blank=True)

    class Meta:
        ordering = ["-created_at"]
        unique_together = ("candidate", "job")
        indexes = [models.Index(fields=["job", "status"]), models.Index(fields=["candidate", "status"])]

    def __str__(self):
        return f"{self.candidate.display_name} -> {self.job.title}"

    def mark_status(self, status, save=True):
        if status not in dict(self.STATUS_CHOICES):
            raise ValueError("Invalid application status.")
        self.status = status
        self.status_updated_at = timezone.now()
        if save:
            self.save(update_fields=["status", "status_updated_at", "updated_at"])


class MatchAssessment(TimeStampedModel):
    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="assessments")
    score = models.DecimalField(max_digits=5, decimal_places=2)
    skill_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    experience_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    education_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    certification_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    similarity_score = models.DecimalField(max_digits=5, decimal_places=2, default=0)
    matched_skills = models.JSONField(default=list)
    missing_skills = models.JSONField(default=list)
    relevant_experience = models.JSONField(default=list)
    explanation = models.JSONField(default=list)
    protected_attributes_ignored = models.JSONField(default=list)
    model_version = models.CharField(max_length=80, default="explainable-matcher-v1")
    is_latest = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Match {self.score}% for {self.application}"
