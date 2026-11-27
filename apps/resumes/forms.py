from pathlib import Path

from django import forms
from django.conf import settings

from apps.jobs.models import JobSkill
from apps.resumes.models import CandidateSkill, Resume


class ResumeUploadForm(forms.ModelForm):
    class Meta:
        model = Resume
        fields = ("title", "file", "is_primary")
        widgets = {"title": forms.TextInput(attrs={"placeholder": "Senior Python resume"})}

    def clean_file(self):
        upload = self.cleaned_data["file"]
        suffix = Path(upload.name).suffix.lower()
        if suffix not in settings.ALLOWED_RESUME_EXTENSIONS:
            raise forms.ValidationError("Upload a PDF, DOCX or TXT file.")
        if upload.size > settings.MAX_RESUME_SIZE:
            raise forms.ValidationError("Resume must be 10 MB or smaller.")
        return upload


class ResumeCorrectionForm(forms.Form):
    skills = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), help_text="Comma-separated skills.")
    summary = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), required=False)
    education = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), required=False)
    experience = forms.CharField(widget=forms.Textarea(attrs={"rows": 4}), required=False)
    certifications = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), required=False)

    @staticmethod
    def lines_to_records(value):
        return [{"detail": line.strip()} for line in (value or "").splitlines() if line.strip()]


class CandidateSkillForm(forms.ModelForm):
    class Meta:
        model = CandidateSkill
        fields = ("skill", "proficiency", "years_experience")
        widgets = {"skill": forms.Select(attrs={"class": "select-control"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["skill"].queryset = JobSkill.objects.all().order_by("name")
