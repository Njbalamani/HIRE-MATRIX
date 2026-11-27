from django import forms

from apps.accounts.models import User
from apps.applications.models import Application
from apps.interviews.models import InterviewFeedback, InterviewSchedule


class InterviewScheduleForm(forms.ModelForm):
    class Meta:
        model = InterviewSchedule
        fields = ("application", "interviewer", "round", "scheduled_at", "duration_minutes", "location", "meeting_link", "notes")
        widgets = {
            "scheduled_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "notes": forms.Textarea(attrs={"rows": 4}),
        }

    def __init__(self, *args, applications=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["application"].queryset = applications or Application.objects.all()
        self.fields["interviewer"].queryset = User.objects.filter(role__in={User.ROLE_RECRUITER, User.ROLE_ADMIN}, is_active=True)


class InterviewFeedbackForm(forms.ModelForm):
    class Meta:
        model = InterviewFeedback
        fields = ("rating", "technical_score", "communication_score", "strengths", "concerns", "recommendation")
        widgets = {
            "strengths": forms.Textarea(attrs={"rows": 4}),
            "concerns": forms.Textarea(attrs={"rows": 4}),
        }

    def clean_rating(self):
        value = self.cleaned_data["rating"]
        if not 1 <= value <= 5:
            raise forms.ValidationError("Rating must be between 1 and 5.")
        return value
