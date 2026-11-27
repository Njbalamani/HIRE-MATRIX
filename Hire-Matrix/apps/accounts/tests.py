from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.accounts.forms import AccountProfileForm, CandidateProfileForm, RecruiterProfileForm, RegistrationForm
from apps.accounts.models import CandidateProfile, Company, RecruiterProfile
from apps.core.models import AuditLog
from tests.factories import EMPTY_TEMPLATES, create_company, create_user

User = get_user_model()


class RegistrationFormTests(TestCase):
    def test_candidate_registration_creates_user_and_profile(self):
        form = RegistrationForm(
            data={
                "username": "new.candidate",
                "email": "NEW.CANDIDATE@EXAMPLE.TEST",
                "first_name": "Test",
                "last_name": "Candidate",
                "role": User.ROLE_CANDIDATE,
                "company_name": "",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        self.assertEqual(user.email, "new.candidate@example.test")
        self.assertEqual(user.role, User.ROLE_CANDIDATE)
        self.assertTrue(CandidateProfile.objects.filter(user=user).exists())

    def test_recruiter_registration_creates_company_and_recruiter_profile(self):
        form = RegistrationForm(
            data={
                "username": "new.recruiter",
                "email": "new.recruiter@example.test",
                "first_name": "Test",
                "last_name": "Recruiter",
                "role": User.ROLE_RECRUITER,
                "company_name": "Synthetic Staffing Co",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            }
        )
        self.assertTrue(form.is_valid(), form.errors)
        user = form.save()
        company = Company.objects.get(name="Synthetic Staffing Co")
        profile = RecruiterProfile.objects.get(user=user)
        self.assertEqual(user.role, User.ROLE_RECRUITER)
        self.assertEqual(company.created_by, user)
        self.assertEqual(profile.company, company)

    def test_recruiter_registration_requires_company_name(self):
        form = RegistrationForm(
            data={
                "username": "no.company.recruiter",
                "email": "no.company@example.test",
                "role": User.ROLE_RECRUITER,
                "company_name": "",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("company_name", form.errors)

    def test_recruiter_registration_cannot_join_existing_company_by_name(self):
        create_company("Existing Synthetic Co", created_by=create_user("existing.company.owner", role=User.ROLE_RECRUITER))
        form = RegistrationForm(
            data={
                "username": "unauthorized.recruiter",
                "email": "unauthorized.recruiter@example.test",
                "role": User.ROLE_RECRUITER,
                "company_name": "existing synthetic co",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("company_name", form.errors)
        self.assertFalse(User.objects.filter(username="unauthorized.recruiter").exists())

    def test_duplicate_email_is_rejected_case_insensitively(self):
        create_user("existing.user", email="existing@example.test")
        form = RegistrationForm(
            data={
                "username": "another.user",
                "email": "EXISTING@example.test",
                "role": User.ROLE_CANDIDATE,
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("email", form.errors)

    def test_weak_password_is_rejected(self):
        form = RegistrationForm(
            data={
                "username": "weak.password",
                "email": "weak.password@example.test",
                "role": User.ROLE_CANDIDATE,
                "password1": "123456789",
                "password2": "123456789",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("password2", form.errors)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class RegistrationViewTests(TestCase):
    def test_registration_logs_in_and_redirects_candidate(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "view.candidate",
                "email": "view.candidate@example.test",
                "role": User.ROLE_CANDIDATE,
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            },
        )
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)
        self.assertTrue(User.objects.filter(username="view.candidate").exists())
        self.assertTrue(AuditLog.objects.filter(action="user.login", model_name="User").exists())

    def test_registration_redirects_recruiter_to_recruiter_dashboard(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "view.recruiter",
                "email": "view.recruiter@example.test",
                "role": User.ROLE_RECRUITER,
                "company_name": "View Synthetic Co",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            },
        )
        self.assertRedirects(response, reverse("core:recruiter_dashboard"), fetch_redirect_response=False)
        self.assertTrue(Company.objects.filter(name="View Synthetic Co").exists())

    def test_authenticated_user_is_redirected_away_from_registration(self):
        self.client.force_login(create_user("already.signed.in"))
        response = self.client.get(reverse("accounts:register"))
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)

    def test_invalid_registration_renders_form_errors(self):
        response = self.client.post(
            reverse("accounts:register"),
            {
                "username": "invalid.recruiter",
                "email": "invalid.recruiter@example.test",
                "role": User.ROLE_RECRUITER,
                "company_name": "",
                "password1": "SyntheticPassw0rd!",
                "password2": "SyntheticPassw0rd!",
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("company_name", response.context["form"].errors)


class ProfileFormTests(TestCase):
    def test_account_profile_form_normalizes_email_and_rejects_duplicates(self):
        user = create_user("profile.owner", email="profile.owner@example.test")
        create_user("other.owner", email="other.owner@example.test")
        form = AccountProfileForm(
            data={
                "first_name": "Synthetic",
                "last_name": "Owner",
                "email": "PROFILE.OWNER@EXAMPLE.TEST",
                "phone": "+10000000000",
                "location": "Test City",
                "headline": "Test headline",
                "timezone": "UTC",
            },
            instance=user,
        )
        self.assertTrue(form.is_valid(), form.errors)
        self.assertEqual(form.cleaned_data["email"], "profile.owner@example.test")

        duplicate = AccountProfileForm(
            data={"email": "OTHER.OWNER@EXAMPLE.TEST", "timezone": "UTC"},
            instance=user,
        )
        self.assertFalse(duplicate.is_valid())
        self.assertIn("email", duplicate.errors)

    def test_candidate_profile_form_updates_details_and_consent(self):
        user = create_user("candidate.details")
        profile = CandidateProfile.objects.get(user=user)
        form = CandidateProfileForm(
            data={
                "current_title": "Python Developer",
                "summary": "Synthetic summary for form validation.",
                "location": "Remote",
                "desired_roles": "Back-end developer",
                "seniority": "Mid",
                "years_experience": "4",
                "notice_period_days": "14",
                "salary_expectation": "90000.00",
                "source": "test suite",
                "data_processing_consent": "on",
            },
            instance=profile,
        )
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(updated.years_experience, 4)
        self.assertTrue(updated.data_processing_consent)

    def test_recruiter_profile_form_cannot_change_company(self):
        recruiter = create_user("recruiter.details", role=User.ROLE_RECRUITER)
        company = create_company("Details Synthetic Co", created_by=recruiter)
        other_company = create_company("Other Synthetic Co", created_by=recruiter)
        recruiter.recruiter_profile.company = company
        recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        form = RecruiterProfileForm(
            data={"company": other_company.pk, "job_title": "Talent Partner", "can_publish_jobs": "on"},
            instance=recruiter.recruiter_profile,
        )
        self.assertTrue(form.is_valid(), form.errors)
        updated = form.save()
        self.assertEqual(updated.company, company)
        self.assertEqual(updated.job_title, "Talent Partner")
        self.assertTrue(updated.can_publish_jobs)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class ProfileViewTests(TestCase):
    def test_candidate_profile_post_updates_both_forms_and_records_audit(self):
        candidate = create_user("profile.view.candidate")
        self.client.force_login(candidate)
        response = self.client.post(
            reverse("accounts:profile"),
            {
                "first_name": "Synthetic",
                "last_name": "Candidate",
                "email": "profile.view.candidate@example.test",
                "phone": "10000000001",
                "location": "Remote",
                "headline": "Python developer",
                "timezone": "UTC",
                "current_title": "Python Developer",
                "summary": "Updated synthetic summary.",
                "desired_roles": "Back-end roles",
                "seniority": "Mid",
                "years_experience": "5",
                "notice_period_days": "10",
                "salary_expectation": "95000.00",
                "source": "test suite",
                "data_processing_consent": "on",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        candidate.refresh_from_db()
        profile = CandidateProfile.objects.get(user=candidate)
        self.assertEqual(candidate.headline, "Python developer")
        self.assertEqual(profile.years_experience, 5)
        self.assertTrue(profile.data_processing_consent)
        audit = AuditLog.objects.get(action="profile.updated")
        self.assertEqual(audit.actor, candidate)
        self.assertEqual(audit.object_id, str(candidate.pk))

    def test_recruiter_profile_post_updates_recruiter_details(self):
        recruiter = create_user("profile.view.recruiter", role=User.ROLE_RECRUITER)
        company = create_company("Profile View Synthetic Co", created_by=recruiter)
        recruiter.recruiter_profile.company = company
        recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.client.force_login(recruiter)
        response = self.client.post(
            reverse("accounts:profile"),
            {
                "first_name": "Synthetic",
                "last_name": "Recruiter",
                "email": "profile.view.recruiter@example.test",
                "timezone": "UTC",
                "company": company.pk,
                "job_title": "Engineering Recruiter",
                "can_publish_jobs": "on",
            },
        )
        self.assertRedirects(response, reverse("accounts:profile"), fetch_redirect_response=False)
        profile = RecruiterProfile.objects.get(user=recruiter)
        self.assertEqual(profile.company, company)
        self.assertEqual(profile.job_title, "Engineering Recruiter")
        self.assertTrue(profile.can_publish_jobs)

    def test_anonymous_profile_request_redirects_to_login(self):
        response = self.client.get(reverse("accounts:profile"))
        expected = f"{reverse('accounts:login')}?next={reverse('accounts:profile')}"
        self.assertRedirects(response, expected, fetch_redirect_response=False)


class CompanyAndRoleManagementTests(TestCase):
    def test_role_properties_and_dashboard_urls(self):
        candidate = create_user("roles.candidate")
        recruiter = create_user("roles.recruiter", role=User.ROLE_RECRUITER)
        admin = create_user("roles.admin", role=User.ROLE_ADMIN, is_staff=True)
        superuser = create_user("roles.superuser", is_superuser=True, is_staff=True)
        self.assertTrue(candidate.is_candidate_role)
        self.assertEqual(candidate.dashboard_url_name(), "core:candidate_dashboard")
        self.assertTrue(recruiter.is_recruiter_role)
        self.assertEqual(recruiter.dashboard_url_name(), "core:recruiter_dashboard")
        self.assertTrue(admin.is_admin_role)
        self.assertEqual(admin.dashboard_url_name(), "core:admin_dashboard")
        self.assertTrue(superuser.is_admin_role)
        self.assertEqual(superuser.dashboard_url_name(), "core:admin_dashboard")

    def test_company_creation_assigns_company_to_recruiter_and_records_audit(self):
        recruiter = create_user("company.recruiter", role=User.ROLE_RECRUITER)
        self.client.force_login(recruiter)
        response = self.client.post(
            reverse("accounts:company_create"),
            {
                "name": "Company View Synthetic Co",
                "website": "https://synthetic.example.test",
                "industry": "Software",
                "company_size": "50-200",
                "description": "Synthetic company for tests.",
            },
        )
        self.assertRedirects(response, reverse("core:recruiter_dashboard"), fetch_redirect_response=False)
        company = Company.objects.get(name="Company View Synthetic Co")
        self.assertEqual(RecruiterProfile.objects.get(user=recruiter).company, company)
        self.assertTrue(AuditLog.objects.filter(action="company.created", object_id=str(company.pk)).exists())

    def test_candidate_cannot_create_company(self):
        candidate = create_user("company.candidate")
        self.client.force_login(candidate)
        response = self.client.post(reverse("accounts:company_create"), {"name": "Should Not Exist"})
        self.assertRedirects(response, reverse("core:candidate_dashboard"), fetch_redirect_response=False)
        self.assertFalse(Company.objects.filter(name="Should Not Exist").exists())

    def test_admin_role_update_creates_profile_and_records_audit(self):
        admin = create_user("admin.manager", role=User.ROLE_ADMIN, is_staff=True)
        target = create_user("role.target")
        self.client.force_login(admin)
        response = self.client.post(reverse("accounts:user_role_update", args=[target.pk]), {"role": User.ROLE_RECRUITER})
        self.assertRedirects(response, reverse("accounts:user_management"), fetch_redirect_response=False)
        target.refresh_from_db()
        self.assertEqual(target.role, User.ROLE_RECRUITER)
        self.assertFalse(target.is_staff)
        self.assertTrue(RecruiterProfile.objects.filter(user=target).exists())
        audit = AuditLog.objects.get(action="user.role_changed")
        self.assertEqual(audit.detail, {"from": User.ROLE_CANDIDATE, "to": User.ROLE_RECRUITER})

    def test_admin_cannot_demote_own_account(self):
        admin = create_user("admin.self", role=User.ROLE_ADMIN, is_staff=True)
        self.client.force_login(admin)
        response = self.client.post(reverse("accounts:user_role_update", args=[admin.pk]), {"role": User.ROLE_CANDIDATE})
        self.assertRedirects(response, reverse("accounts:user_management"), fetch_redirect_response=False)
        admin.refresh_from_db()
        self.assertEqual(admin.role, User.ROLE_ADMIN)
        self.assertFalse(AuditLog.objects.filter(action="user.role_changed").exists())

    def test_recruiter_cannot_update_roles(self):
        recruiter = create_user("roles.recruiter.denied", role=User.ROLE_RECRUITER)
        target = create_user("roles.target.denied")
        self.client.force_login(recruiter)
        response = self.client.post(reverse("accounts:user_role_update", args=[target.pk]), {"role": User.ROLE_ADMIN})
        self.assertRedirects(response, reverse("core:recruiter_dashboard"), fetch_redirect_response=False)
        target.refresh_from_db()
        self.assertEqual(target.role, User.ROLE_CANDIDATE)

    def test_role_update_requires_post(self):
        admin = create_user("admin.get", role=User.ROLE_ADMIN, is_staff=True)
        target = create_user("role.get.target")
        self.client.force_login(admin)
        response = self.client.get(reverse("accounts:user_role_update", args=[target.pk]))
        self.assertRedirects(response, reverse("accounts:user_management"), fetch_redirect_response=False)


class AccountApiSecurityTests(TestCase):
    def setUp(self):
        self.client = APIClient()
        self.recruiter = create_user("accounts.api.recruiter", role=User.ROLE_RECRUITER)
        self.own_company = create_company("API Own Synthetic Co", created_by=self.recruiter)
        self.other_company = create_company("API Other Synthetic Co", created_by=self.recruiter)
        self.profile, _ = RecruiterProfile.objects.get_or_create(user=self.recruiter)
        self.profile.company = self.own_company
        self.profile.save(update_fields=["company", "updated_at"])

    def test_recruiter_cannot_assign_another_company_via_api(self):
        self.client.force_authenticate(user=self.recruiter)
        response = self.client.patch(
            f"/api/recruiter-profiles/{self.profile.pk}/",
            {"company": self.other_company.pk, "job_title": "Talent Partner"},
            format="json",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.company, self.own_company)
        self.assertEqual(response.json()["company"], self.own_company.pk)
