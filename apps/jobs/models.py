from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify

from apps.accounts.models import Company, User
from apps.core.models import TimeStampedModel


class JobSkill(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    category = models.CharField(max_length=80, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = slugify(self.name)
        super().save(*args, **kwargs)


class JobPosting(TimeStampedModel):
    STATUS_DRAFT = "draft"
    STATUS_PUBLISHED = "published"
    STATUS_CLOSED = "closed"
    STATUS_CHOICES = (
        (STATUS_DRAFT, "Draft"),
        (STATUS_PUBLISHED, "Published"),
        (STATUS_CLOSED, "Closed"),
    )

    EMPLOYMENT_CHOICES = (
        ("full_time", "Full-time"),
        ("part_time", "Part-time"),
        ("contract", "Contract"),
        ("internship", "Internship"),
    )
    WORK_MODE_CHOICES = (("onsite", "On-site"), ("hybrid", "Hybrid"), ("remote", "Remote"))

    company = models.ForeignKey(Company, on_delete=models.CASCADE, related_name="jobs")
    recruiter = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="posted_jobs")
    title = models.CharField(max_length=180)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    description = models.TextField()
    responsibilities = models.TextField(blank=True)
    location = models.CharField(max_length=120, blank=True)
    employment_type = models.CharField(max_length=30, choices=EMPLOYMENT_CHOICES, default="full_time")
    work_mode = models.CharField(max_length=20, choices=WORK_MODE_CHOICES, default="onsite")
    seniority = models.CharField(max_length=60, blank=True)
    experience_min_years = models.PositiveIntegerField(default=0)
    experience_max_years = models.PositiveIntegerField(null=True, blank=True)
    salary_min = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    salary_max = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_DRAFT)
    published_at = models.DateTimeField(null=True, blank=True)
    closes_at = models.DateTimeField(null=True, blank=True)
    views_count = models.PositiveIntegerField(default=0)
    skills = models.ManyToManyField(JobSkill, through="JobRequirement", related_name="jobs")

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["status", "published_at"]), models.Index(fields=["company", "status"])]

    def __str__(self):
        return self.title

    def clean(self):
        if self.experience_max_years is not None and self.experience_max_years < self.experience_min_years:
            raise ValidationError("Maximum experience cannot be less than minimum experience.")
        if self.salary_min and self.salary_max and self.salary_max < self.salary_min:
            raise ValidationError("Maximum salary cannot be less than minimum salary.")
        if self.closes_at and self.published_at and self.closes_at <= self.published_at:
            raise ValidationError("Closing date must be after publication.")

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or "role"
            self.slug = f"{base}-{self.company_id or 'company'}"
            suffix = 1
            while JobPosting.objects.filter(slug=self.slug).exclude(pk=self.pk).exists():
                suffix += 1
                self.slug = f"{base}-{self.company_id or 'company'}-{suffix}"
        if self.status == self.STATUS_PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        from django.urls import reverse

        return reverse("jobs:detail", args=[self.slug])

    @property
    def is_open(self):
        if self.status != self.STATUS_PUBLISHED:
            return False
        return not self.closes_at or self.closes_at > timezone.now()

    @property
    def days_open(self):
        if not self.published_at:
            return 0
        end = self.closes_at or timezone.now()
        return max(0, (end - self.published_at).days)

    def requirement_weights(self):
        return {item.skill.name: item.weight for item in self.requirements.select_related("skill")}


class JobRequirement(models.Model):
    job = models.ForeignKey(JobPosting, on_delete=models.CASCADE, related_name="requirements")
    skill = models.ForeignKey(JobSkill, on_delete=models.CASCADE, related_name="job_requirements")
    importance = models.CharField(
        max_length=20,
        choices=(("required", "Required"), ("preferred", "Preferred"), ("bonus", "Bonus")),
        default="required",
    )
    weight = models.DecimalField(max_digits=4, decimal_places=2, default=1.00)

    class Meta:
        unique_together = ("job", "skill")

    def __str__(self):
        return f"{self.skill.name} for {self.job.title}"


def get_or_create_job_skill(name):
    normalized = (name or "").strip()
    skill = JobSkill.objects.filter(name__iexact=normalized).first()
    if skill:
        return skill, False
    return JobSkill.objects.get_or_create(name=normalized)
