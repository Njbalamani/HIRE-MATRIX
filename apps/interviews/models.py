from datetime import timedelta

from django.db import models

from apps.accounts.models import User
from apps.applications.models import Application
from apps.core.models import TimeStampedModel


class InterviewSchedule(TimeStampedModel):
    STATUS_SCHEDULED = "scheduled"
    STATUS_COMPLETED = "completed"
    STATUS_CANCELLED = "cancelled"
    STATUS_RESCHEDULED = "rescheduled"
    STATUS_CHOICES = (
        (STATUS_SCHEDULED, "Scheduled"),
        (STATUS_COMPLETED, "Completed"),
        (STATUS_CANCELLED, "Cancelled"),
        (STATUS_RESCHEDULED, "Rescheduled"),
    )
    ROUND_CHOICES = (
        ("screening", "Screening"),
        ("technical", "Technical"),
        ("manager", "Manager"),
        ("final", "Final"),
    )

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="interviews")
    interviewer = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="interviews_to_conduct")
    round = models.CharField(max_length=20, choices=ROUND_CHOICES, default="technical")
    scheduled_at = models.DateTimeField()
    duration_minutes = models.PositiveIntegerField(default=45)
    location = models.CharField(max_length=220, blank=True)
    meeting_link = models.URLField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default=STATUS_SCHEDULED)
    notes = models.TextField(blank=True)
    created_by = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="scheduled_interviews")
    reminder_sent_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["scheduled_at"]
        indexes = [models.Index(fields=["status", "scheduled_at"])]

    def __str__(self):
        return f"{self.round.title()} interview for {self.application.candidate.display_name}"

    @property
    def end_time(self):
        return self.scheduled_at + timedelta(minutes=self.duration_minutes)


class InterviewFeedback(TimeStampedModel):
    RECOMMENDATION_CHOICES = (
        ("proceed", "Proceed"),
        ("hold", "Hold"),
        ("not_proceed", "Do not proceed"),
    )

    interview = models.ForeignKey(InterviewSchedule, on_delete=models.CASCADE, related_name="feedback")
    interviewer = models.ForeignKey(User, null=True, blank=True, on_delete=models.SET_NULL, related_name="interview_feedback")
    rating = models.PositiveSmallIntegerField(default=3)
    technical_score = models.PositiveSmallIntegerField(default=3)
    communication_score = models.PositiveSmallIntegerField(default=3)
    strengths = models.TextField(blank=True)
    concerns = models.TextField(blank=True)
    recommendation = models.CharField(max_length=20, choices=RECOMMENDATION_CHOICES, default="hold")
    submitted_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-submitted_at"]
        unique_together = ("interview", "interviewer")

    def __str__(self):
        return f"Feedback by {self.interviewer.display_name if self.interviewer else 'unknown'}"
