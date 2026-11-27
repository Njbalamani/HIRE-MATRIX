from django.contrib.auth.models import AbstractUser
from django.db import models

from apps.core.models import TimeStampedModel


class User(AbstractUser):
    ROLE_CANDIDATE = "candidate"
    ROLE_RECRUITER = "recruiter"
    ROLE_ADMIN = "admin"
    ROLE_CHOICES = (
        (ROLE_CANDIDATE, "Candidate"),
        (ROLE_RECRUITER, "Recruiter"),
        (ROLE_ADMIN, "Administrator"),
    )

    email = models.EmailField(unique=True)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default=ROLE_CANDIDATE)
    phone = models.CharField(max_length=30, blank=True)
    location = models.CharField(max_length=120, blank=True)
    headline = models.CharField(max_length=180, blank=True)
    timezone = models.CharField(max_length=60, default="UTC")

    class Meta:
        ordering = ["username"]

    @property
    def is_candidate_role(self):
        return self.role == self.ROLE_CANDIDATE

    @property
    def is_recruiter_role(self):
        return self.role == self.ROLE_RECRUITER

    @property
    def is_admin_role(self):
        return self.role == self.ROLE_ADMIN or self.is_superuser

    @property
    def display_name(self):
        return self.get_full_name().strip() or self.username

    def dashboard_url_name(self):
        if self.is_admin_role:
            return "core:admin_dashboard"
        if self.is_recruiter_role:
            return "core:recruiter_dashboard"
        return "core:candidate_dashboard"


class Company(TimeStampedModel):
    name = models.CharField(max_length=180, unique=True)
    website = models.URLField(blank=True)
    industry = models.CharField(max_length=120, blank=True)
    company_size = models.CharField(max_length=40, blank=True)
    description = models.TextField(blank=True)
    logo = models.ImageField(upload_to="companies/%Y/%m/%d/", blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="companies")

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class CandidateProfile(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="candidate_profile")
    current_title = models.CharField(max_length=180, blank=True)
    summary = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    desired_roles = models.CharField(max_length=240, blank=True)
    seniority = models.CharField(max_length=60, blank=True)
    years_experience = models.PositiveIntegerField(default=0)
    notice_period_days = models.PositiveIntegerField(null=True, blank=True)
    salary_expectation = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    source = models.CharField(max_length=80, blank=True)
    data_processing_consent = models.BooleanField(default=False)
    data_deletion_requested = models.BooleanField(default=False)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Candidate profile: {self.user.display_name}"


class RecruiterProfile(TimeStampedModel):
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name="recruiter_profile")
    company = models.ForeignKey(Company, null=True, blank=True, on_delete=models.SET_NULL, related_name="recruiters")
    job_title = models.CharField(max_length=120, blank=True)
    can_publish_jobs = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Recruiter profile: {self.user.display_name}"
