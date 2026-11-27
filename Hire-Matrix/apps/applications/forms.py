from django import forms

from apps.applications.models import Application
from apps.resumes.models import Resume


class ApplicationForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ("resume", "cover_letter")
        widgets = {"cover_letter": forms.Textarea(attrs={"rows": 6, "placeholder": "Explain your fit for this role."})}

    def __init__(self, *args, candidate=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["resume"].queryset = Resume.objects.filter(candidate=candidate).order_by("-is_primary", "-created_at")
        self.fields["resume"].required = False


class ApplicationStatusForm(forms.ModelForm):
    class Meta:
        model = Application
        fields = ("status", "recruiter_notes")
        widgets = {"recruiter_notes": forms.Textarea(attrs={"rows": 4})}
