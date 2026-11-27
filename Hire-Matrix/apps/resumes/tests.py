from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from rest_framework.test import APIClient

from apps.applications.models import Application
from apps.core.models import AuditLog
from apps.jobs.models import JobPosting, JobSkill
from apps.resumes.forms import CandidateSkillForm, ResumeCorrectionForm, ResumeUploadForm
from apps.resumes.models import CandidateSkill, Resume
from apps.resumes.services import apply_corrections, build_extraction, extract_skills, extract_text, normalize_text, parse_resume, sync_candidate_skills
from tests.factories import DEFAULT_RESUME_TEXT, EMPTY_TEMPLATES, TemporaryMediaTestCase, create_company, create_job, create_txt_resume, create_user, sha256_text, txt_upload

User = get_user_model()


class ResumeParsingServiceTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.candidate = create_user("resume.service.candidate")

    def test_txt_resume_is_parsed_and_skills_are_synced(self):
        resume = create_txt_resume(self.candidate)
        extraction = parse_resume(resume)
        resume.refresh_from_db()
        self.assertEqual(resume.status, Resume.STATUS_PARSED)
        self.assertEqual(resume.raw_text, normalize_text(DEFAULT_RESUME_TEXT))
        self.assertEqual(resume.checksum, sha256_text(DEFAULT_RESUME_TEXT))
        self.assertEqual(resume.size_bytes, len(DEFAULT_RESUME_TEXT.encode("utf-8")))
        self.assertIsNotNone(resume.parsed_at)
        self.assertIn("python", extraction.skills)
        self.assertIn("django", extraction.skills)
        self.assertIn("postgresql", extraction.skills)
        self.assertEqual(extraction.experience_years, 5)
        self.assertEqual(len(extraction.education), 1)
        self.assertTrue(extraction.certifications)
        self.assertEqual(extraction.confidence, Decimal("85.00"))
        names = set(
            CandidateSkill.objects.filter(candidate=self.candidate, source=CandidateSkill.SOURCE_RESUME).values_list(
                "skill__name", flat=True
            )
        )
        self.assertTrue({"python", "django", "postgresql"}.issubset(names))

    def test_skill_extraction_uses_vocabulary_and_database_skills(self):
        JobSkill.objects.create(name="SyntheticFramework")
        found = extract_skills("Django REST Framework, SyntheticFramework and python")
        self.assertIn("django rest framework", found)
        self.assertIn("syntheticframework", found)
        self.assertIn("python", found)

    def test_unsupported_extension_marks_resume_as_failed(self):
        resume = create_txt_resume(self.candidate, filename="unsupported.exe")
        with self.assertRaises(ValidationError):
            parse_resume(resume)
        resume.refresh_from_db()
        self.assertEqual(resume.status, Resume.STATUS_FAILED)
        self.assertTrue(resume.error_message)

    def test_malformed_pdf_marks_resume_as_failed(self):
        resume = create_txt_resume(self.candidate, filename="malformed.pdf")
        with self.assertRaises(ValidationError):
            parse_resume(resume)
        resume.refresh_from_db()
        self.assertEqual(resume.status, Resume.STATUS_FAILED)
        self.assertTrue(resume.error_message)

    def test_apply_corrections_updates_extraction_and_replaces_resume_skills(self):
        resume = create_txt_resume(self.candidate)
        extraction = parse_resume(resume)
        updated = apply_corrections(
            extraction,
            {
                "skills": [" Python ", "pytest", ""],
                "summary": "Corrected synthetic summary.",
                "education": [{"detail": "Corrected degree"}],
                "experience": [{"detail": "Corrected role"}],
                "certifications": ["Corrected certificate"],
            },
            self.candidate,
        )
        self.assertTrue(updated.manually_corrected)
        self.assertEqual(updated.corrected_by, self.candidate)
        self.assertEqual(updated.skills, ["Python", "pytest"])
        self.assertEqual(updated.education, [{"detail": "Corrected degree"}])
        names = set(
            CandidateSkill.objects.filter(candidate=self.candidate, source=CandidateSkill.SOURCE_RESUME).values_list(
                "skill__name", flat=True
            )
        )
        self.assertEqual(names, {"python", "pytest"})

    def test_sync_candidate_skills_keeps_manual_entries(self):
        python_skill, _ = JobSkill.objects.get_or_create(name="python")
        CandidateSkill.objects.create(
            candidate=self.candidate,
            skill=python_skill,
            source=CandidateSkill.SOURCE_MANUAL,
            proficiency="Advanced",
        )
        sync_candidate_skills(self.candidate, ["django"])
        manual = CandidateSkill.objects.get(candidate=self.candidate, source=CandidateSkill.SOURCE_MANUAL)
        self.assertEqual(manual.skill, python_skill)
        self.assertTrue(
            CandidateSkill.objects.filter(
                candidate=self.candidate,
                source=CandidateSkill.SOURCE_RESUME,
                skill__name="django",
            ).exists()
        )

    def test_normalize_text_and_build_extraction(self):
        self.assertEqual(normalize_text("  one\r\ntwo\t three "), "one\ntwo three")
        payload = build_extraction("Python developer with 2 years experience")
        self.assertEqual(payload["experience_years"], 2)
        self.assertEqual(payload["confidence"], Decimal("85.00"))
        self.assertIn("python", payload["skills"])

    def test_extract_text_rejects_disallowed_extension(self):
        resume = create_txt_resume(self.candidate, filename="resume.exe")
        with self.assertRaises(ValidationError):
            extract_text(resume)


class ResumeFormTests(TestCase):
    def test_upload_form_accepts_txt_file(self):
        form = ResumeUploadForm(
            data={"title": "Synthetic resume", "is_primary": True},
            files={"file": txt_upload("accepted.txt")},
        )
        self.assertTrue(form.is_valid(), form.errors)

    def test_upload_form_rejects_disallowed_extension(self):
        form = ResumeUploadForm(
            data={"title": "Synthetic resume"},
            files={"file": txt_upload("rejected.exe")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    @override_settings(MAX_RESUME_SIZE=16)
    def test_upload_form_rejects_oversized_file(self):
        form = ResumeUploadForm(
            data={"title": "Synthetic resume"},
            files={"file": SimpleUploadedFile("large.txt", b"x" * 64, content_type="text/plain")},
        )
        self.assertFalse(form.is_valid())
        self.assertIn("file", form.errors)

    def test_correction_form_lines_to_records(self):
        self.assertEqual(
            ResumeCorrectionForm.lines_to_records("first\n\n second\n"),
            [{"detail": "first"}, {"detail": "second"}],
        )

    def test_candidate_skill_form_validates(self):
        skill = JobSkill.objects.create(name="Pytest")
        form = CandidateSkillForm(data={"skill": skill.pk, "proficiency": "Advanced", "years_experience": "3"})
        self.assertTrue(form.is_valid(), form.errors)


@override_settings(TEMPLATES=EMPTY_TEMPLATES)
class ResumeViewTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.company = create_company("Resume View Synthetic Co")
        self.recruiter = create_user("resumes.recruiter", role=User.ROLE_RECRUITER)
        self.recruiter.recruiter_profile.company = self.company
        self.recruiter.recruiter_profile.save(update_fields=["company", "updated_at"])
        self.candidate = create_user("resumes.candidate")
        self.job = create_job(self.company, self.recruiter, title="Resume Engineer", status=JobPosting.STATUS_PUBLISHED)

    def test_upload_view_parses_txt_and_records_audit(self):
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("resumes:upload"),
            {"title": "Uploaded synthetic resume", "file": txt_upload("uploaded_resume.txt"), "is_primary": "on"},
        )
        created = self.candidate.resumes.get(title="Uploaded synthetic resume")
        self.assertRedirects(response, reverse("resumes:detail", args=[created.pk]), fetch_redirect_response=False)
        self.assertEqual(created.status, Resume.STATUS_PARSED)
        self.assertTrue(
            CandidateSkill.objects.filter(candidate=self.candidate, source=CandidateSkill.SOURCE_RESUME).exists()
        )
        self.assertTrue(AuditLog.objects.filter(action="resume.uploaded", object_id=str(created.pk)).exists())

    def test_upload_view_rejects_disallowed_extension(self):
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("resumes:upload"),
            {"title": "Rejected resume", "file": txt_upload("rejected.exe")},
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(self.candidate.resumes.exists())

    def test_recruiter_cannot_upload_resume(self):
        self.client.force_login(self.recruiter)
        response = self.client.post(
            reverse("resumes:upload"),
            {"title": "Denied resume", "file": txt_upload("denied.txt")},
        )
        self.assertRedirects(response, reverse("core:recruiter_dashboard"), fetch_redirect_response=False)
        self.assertFalse(Resume.objects.filter(title="Denied resume").exists())

    def test_detail_allows_owner_and_hiring_recruiter(self):
        resume = create_txt_resume(self.candidate)
        parse_resume(resume)
        Application.objects.create(candidate=self.candidate, job=self.job, resume=resume)
        self.client.force_login(self.recruiter)
        self.assertEqual(self.client.get(reverse("resumes:detail", args=[resume.pk])).status_code, 200)
        self.client.force_login(create_user("resumes.stranger"))
        self.assertEqual(self.client.get(reverse("resumes:detail", args=[resume.pk])).status_code, 404)

    def test_correction_view_updates_extraction_and_records_audit(self):
        resume = create_txt_resume(self.candidate)
        extraction = parse_resume(resume)
        self.client.force_login(self.candidate)
        response = self.client.post(
            reverse("resumes:correct", args=[resume.pk]),
            {
                "skills": "python, pytest",
                "summary": "Corrected summary through view.",
                "education": "Corrected degree",
                "experience": "Corrected role",
                "certifications": "Corrected certificate",
            },
        )
        self.assertRedirects(response, reverse("resumes:detail", args=[resume.pk]), fetch_redirect_response=False)
        extraction.refresh_from_db()
        self.assertEqual(extraction.skills, ["python", "pytest"])
        self.assertTrue(extraction.manually_corrected)
        self.assertTrue(AuditLog.objects.filter(action="resume.corrected", object_id=str(resume.pk)).exists())

    def test_skill_add_and_delete_views(self):
        skill = JobSkill.objects.create(name="Selenium")
        self.client.force_login(self.candidate)
        added = self.client.post(
            reverse("resumes:skill_add"),
            {"skill": skill.pk, "proficiency": "Intermediate", "years_experience": "2"},
        )
        self.assertRedirects(added, reverse("resumes:list"), fetch_redirect_response=False)
        record = CandidateSkill.objects.get(candidate=self.candidate, skill=skill)
        self.assertEqual(record.source, CandidateSkill.SOURCE_MANUAL)
        deleted = self.client.post(reverse("resumes:skill_delete", args=[record.pk]))
        self.assertRedirects(deleted, reverse("resumes:list"), fetch_redirect_response=False)
        self.assertFalse(CandidateSkill.objects.filter(pk=record.pk).exists())

    def test_delete_view_removes_resume_file_and_records_audit(self):
        resume = create_txt_resume(self.candidate)
        stored_path = Path(self.media_directory.name) / resume.file.name
        self.client.force_login(self.candidate)
        response = self.client.post(reverse("resumes:delete", args=[resume.pk]))
        self.assertRedirects(response, reverse("resumes:list"), fetch_redirect_response=False)
        self.assertFalse(Resume.objects.filter(pk=resume.pk).exists())
        self.assertFalse(stored_path.exists())
        self.assertTrue(AuditLog.objects.filter(action="resume.deleted", object_id=str(resume.pk)).exists())


class ResumeApiTests(TemporaryMediaTestCase):
    def setUp(self):
        super().setUp()
        self.client = APIClient()
        self.candidate = create_user("resumes.api.candidate")
        self.recruiter = create_user("resumes.api.recruiter", role=User.ROLE_RECRUITER)

    def test_candidate_can_upload_and_parse_resume_via_api(self):
        self.client.force_authenticate(user=self.candidate)
        created = self.client.post(
            "/api/resumes/",
            {"title": "API resume", "file": txt_upload("api_resume.txt"), "is_primary": True},
            format="multipart",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(created.status_code, 201, created.content)
        resume = self.candidate.resumes.get(title="API resume")
        parsed = self.client.post(f"/api/resumes/{resume.pk}/parse/", {}, format="json", HTTP_ACCEPT="application/json")
        self.assertEqual(parsed.status_code, 200, parsed.content)
        self.assertIn("python", parsed.json()["skills"])

    def test_api_upload_rejects_disallowed_extension(self):
        self.client.force_authenticate(user=self.candidate)
        response = self.client.post(
            "/api/resumes/",
            {"title": "Rejected API resume", "file": txt_upload("rejected_api.exe")},
            format="multipart",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertIn("file", response.json())
        self.assertFalse(Resume.objects.filter(title="Rejected API resume").exists())

    def test_recruiter_cannot_upload_resume_via_api(self):
        self.client.force_authenticate(user=self.recruiter)
        response = self.client.post(
            "/api/resumes/",
            {"title": "Denied API resume", "file": txt_upload("denied_api.txt")},
            format="multipart",
            HTTP_ACCEPT="application/json",
        )
        self.assertEqual(response.status_code, 403)
