from django import forms

from apps.jobs.models import JobPosting, JobRequirement, JobSkill, get_or_create_job_skill


class JobPostingForm(forms.ModelForm):
    skills = forms.ModelMultipleChoiceField(queryset=JobSkill.objects.all(), required=False)
    new_skills = forms.CharField(max_length=400, required=False, help_text="Comma-separated skills to add.")

    class Meta:
        model = JobPosting
        fields = (
            "title",
            "description",
            "responsibilities",
            "location",
            "employment_type",
            "work_mode",
            "seniority",
            "experience_min_years",
            "experience_max_years",
            "salary_min",
            "salary_max",
            "status",
            "closes_at",
            "skills",
            "new_skills",
        )
        widgets = {
            "description": forms.Textarea(attrs={"rows": 7}),
            "responsibilities": forms.Textarea(attrs={"rows": 5}),
            "closes_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def clean_new_skills(self):
        return [part.strip() for part in self.cleaned_data.get("new_skills", "").split(",") if part.strip()]

    def save(self, commit=True):
        job = super().save(commit=False)
        if commit:
            job.save()
            selected = list(self.cleaned_data.get("skills", []))
            for name in self.cleaned_data.get("new_skills", []):
                skill, _ = get_or_create_job_skill(name)
                selected.append(skill)
            JobRequirement.objects.filter(job=job).exclude(skill__in=selected).delete()
            for skill in selected:
                JobRequirement.objects.get_or_create(job=job, skill=skill, defaults={"importance": "required", "weight": 1})
        return job


class JobSearchForm(forms.Form):
    query = forms.CharField(max_length=160, required=False)
    location = forms.CharField(max_length=120, required=False)
    employment_type = forms.ChoiceField(choices=(("", "Any type"),) + JobPosting.EMPLOYMENT_CHOICES, required=False)
    work_mode = forms.ChoiceField(choices=(("", "Any mode"),) + JobPosting.WORK_MODE_CHOICES, required=False)
    skill = forms.CharField(max_length=100, required=False)
