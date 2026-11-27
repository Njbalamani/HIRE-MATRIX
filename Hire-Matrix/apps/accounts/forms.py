from django import forms
from django.contrib.auth.forms import UserCreationForm

from apps.accounts.models import CandidateProfile, Company, RecruiterProfile, User


class RegistrationForm(UserCreationForm):
    email = forms.EmailField(required=True)
    role = forms.ChoiceField(choices=((User.ROLE_CANDIDATE, "Candidate"), (User.ROLE_RECRUITER, "Recruiter")))
    company_name = forms.CharField(max_length=180, required=False)

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "role", "company_name", "password1", "password2")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email

    def clean_company_name(self):
        name = self.cleaned_data.get("company_name", "").strip()
        if name and Company.objects.filter(name__iexact=name).exists():
            raise forms.ValidationError(
                "That company name is already registered. Contact an administrator to join the existing company."
            )
        return name

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("role") == User.ROLE_RECRUITER and not cleaned.get("company_name"):
            self.add_error("company_name", "Recruiters must provide a company name.")
        return cleaned

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.role = self.cleaned_data["role"]
        if commit:
            user.save()
            if user.role == User.ROLE_RECRUITER:
                company = Company.objects.create(
                    name=self.cleaned_data["company_name"].strip(),
                    created_by=user,
                )
                profile, _ = RecruiterProfile.objects.get_or_create(user=user)
                profile.company = company
                profile.save(update_fields=["company", "updated_at"])
            elif user.role == User.ROLE_CANDIDATE:
                CandidateProfile.objects.get_or_create(user=user)
        return user


class AccountProfileForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "email", "phone", "location", "headline", "timezone")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class CandidateProfileForm(forms.ModelForm):
    class Meta:
        model = CandidateProfile
        fields = (
            "current_title",
            "summary",
            "location",
            "desired_roles",
            "seniority",
            "years_experience",
            "notice_period_days",
            "salary_expectation",
            "source",
            "data_processing_consent",
        )
        widgets = {"summary": forms.Textarea(attrs={"rows": 4})}


class RecruiterProfileForm(forms.ModelForm):
    class Meta:
        model = RecruiterProfile
        fields = ("job_title", "can_publish_jobs")


class CompanyForm(forms.ModelForm):
    class Meta:
        model = Company
        fields = ("name", "website", "industry", "company_size", "description", "logo")
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}
