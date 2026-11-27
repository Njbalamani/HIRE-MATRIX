import hashlib
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction

from apps.jobs.models import JobSkill, get_or_create_job_skill
from apps.resumes.models import CandidateSkill, Resume, ResumeExtraction

SKILL_VOCABULARY = {
    "python", "django", "django rest framework", "flask", "fastapi", "java", "spring boot", "javascript",
    "typescript", "react", "angular", "vue", "node.js", "html", "css", "sql", "postgresql", "mysql", "sqlite",
    "mongodb", "redis", "celery", "docker", "kubernetes", "aws", "azure", "gcp", "git", "linux", "rest apis",
    "graphql", "machine learning", "deep learning", "nlp", "spacy", "scikit-learn", "pandas", "numpy", "tensorflow",
    "pytorch", "data analysis", "data visualization", "power bi", "tableau", "excel", "project management",
    "agile", "scrum", "communication", "leadership", "problem solving", "testing", "unit testing", "ci/cd",
    "nginx", "gunicorn", "selenium", "pytest", "react native", "android", "ios", "php", "laravel", "c#", ".net",
    "go", "rust", "scala", "r", "matlab", "figma", "ux design", "ui design", "seo", "digital marketing",
}

DEGREE_PATTERN = re.compile(
    r"\b(B\.?Tech|B\.?E\.?|B\.?Sc|B\.?A\.?|B\.?Com|M\.?Tech|M\.?E\.?|M\.?Sc|M\.?A\.?|MBA|MCA|Ph\.?D|Bachelor|Master|Doctorate|Diploma)\b",
    re.IGNORECASE,
)
YEAR_PATTERN = re.compile(r"\b(19|20)\d{2}\b")
EXPERIENCE_PATTERN = re.compile(r"(\d{1,2})\+?\s*(?:years|yrs|year)", re.IGNORECASE)
SECTION_PATTERN = re.compile(r"(?im)^\s*(education|experience|work experience|skills|certifications?|summary|projects?)\s*[:\-]?\s*$")


def normalize_text(text):
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", text or "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return re.sub(r"[ \t]+", " ", text).strip()


def extract_text(resume):
    suffix = Path(resume.original_name or resume.file.name).suffix.lower()
    if suffix not in settings.ALLOWED_RESUME_EXTENSIONS:
        raise ValidationError("Only PDF, DOCX and TXT resumes are supported.")
    with resume.file.open("rb") as handle:
        raw = handle.read()
    if len(raw) > settings.MAX_RESUME_SIZE:
        raise ValidationError("Resume file is too large.")
    resume.checksum = hashlib.sha256(raw).hexdigest()
    resume.size_bytes = len(raw)
    if suffix == ".txt":
        return normalize_text(raw.decode("utf-8", errors="ignore"))
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
            from io import BytesIO

            reader = PdfReader(BytesIO(raw))
            return normalize_text("\n".join(page.extract_text() or "" for page in reader.pages))
        except ImportError as exc:
            raise ValidationError("PDF parsing requires the pypdf package.") from exc
        except Exception as exc:
            raise ValidationError("Invalid or unreadable PDF resume.") from exc
    try:
        from docx import Document
        from io import BytesIO

        document = Document(BytesIO(raw))
        parts = [paragraph.text for paragraph in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return normalize_text("\n".join(parts))
    except ImportError as exc:
        raise ValidationError("DOCX parsing requires the python-docx package.") from exc
    except Exception as exc:
        raise ValidationError("Invalid or unreadable DOCX resume.") from exc


def get_known_skills():
    names = {skill.name.strip().lower() for skill in JobSkill.objects.all()}
    names.update(SKILL_VOCABULARY)
    return sorted(names, key=len, reverse=True)


def extract_skills(text):
    lowered = text.lower()
    found = []
    for skill in get_known_skills():
        pattern = r"(?<![a-z0-9])" + re.escape(skill).replace(r"\ ", r"\s+") + r"(?![a-z0-9])"
        if re.search(pattern, lowered):
            found.append(skill)
    return sorted(set(found))


def extract_education(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    results = []
    for index, line in enumerate(lines):
        if DEGREE_PATTERN.search(line):
            years = YEAR_PATTERN.findall(line)
            context = " ".join(lines[index : index + 3])
            results.append({"degree": line[:180], "years": years, "context": context[:400]})
    return results[:8]


def extract_experience(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    results = []
    total_years = None
    match = EXPERIENCE_PATTERN.search(text)
    if match:
        try:
            total_years = int(match.group(1))
        except (ValueError, TypeError):
            total_years = None
    for line in lines:
        if re.search(r"(?i)\b(engineer|developer|analyst|manager|consultant|designer|scientist|administrator|lead|intern)\b", line):
            years = YEAR_PATTERN.findall(line)
            results.append({"role": line[:180], "years": years, "context": line[:300]})
    return {"total_years": total_years, "roles": results[:12]}


def extract_certifications(text):
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    results = []
    for line in lines:
        if re.search(r"(?i)\b(certified|certification|certificate|aws certified|azure certified|pmp|scrum master|cka)\b", line):
            results.append(line[:200])
    return sorted(set(results))[:10]


def extract_summary(text):
    split = SECTION_PATTERN.split(text)
    if len(split) > 1:
        summary = next((part.strip() for part in split[1::2] if part.strip().lower().startswith("summary")), "")
        if summary:
            return summary[:600]
    first_lines = [line.strip() for line in text.splitlines() if line.strip()][:5]
    return " ".join(first_lines)[:600]


def build_extraction(text):
    skills = extract_skills(text)
    experience = extract_experience(text)
    return {
        "skills": skills,
        "education": extract_education(text),
        "experience": experience.get("roles", []),
        "experience_years": experience.get("total_years") or 0,
        "certifications": extract_certifications(text),
        "summary": extract_summary(text),
        "keywords": skills[:30],
        "confidence": Decimal("85.00") if skills else Decimal("45.00"),
    }


def parse_resume(resume):
    try:
        text = extract_text(resume)
    except Exception as exc:
        resume.status = Resume.STATUS_FAILED
        resume.error_message = str(exc)
        resume.save(update_fields=["status", "error_message", "size_bytes", "checksum", "updated_at"])
        raise

    from django.utils import timezone

    payload = build_extraction(text)
    resume.raw_text = text
    resume.status = Resume.STATUS_PARSED
    resume.error_message = ""
    resume.parsed_at = timezone.now()
    resume.save(update_fields=["raw_text", "status", "error_message", "parsed_at", "size_bytes", "checksum", "updated_at"])

    with transaction.atomic():
        extraction, _ = ResumeExtraction.objects.update_or_create(
            resume=resume,
            defaults={
                "skills": payload["skills"],
                "education": payload["education"],
                "experience": payload["experience"],
                "experience_years": payload["experience_years"],
                "certifications": payload["certifications"],
                "summary": payload["summary"],
                "keywords": payload["keywords"],
                "confidence": payload["confidence"],
            },
        )
        sync_candidate_skills(resume.candidate, payload["skills"])
    return extraction


def sync_candidate_skills(candidate, skills):
    records = []
    for name in skills:
        skill, _ = get_or_create_job_skill(name)
        records.append((skill, name))
    CandidateSkill.objects.filter(candidate=candidate, source=CandidateSkill.SOURCE_RESUME).exclude(
        skill_id__in=[skill.id for skill, _ in records]
    ).delete()
    for skill, _ in records:
        CandidateSkill.objects.get_or_create(candidate=candidate, skill=skill, source=CandidateSkill.SOURCE_RESUME)
    return records


@transaction.atomic
def apply_corrections(extraction, data, user):
    skills = [value.strip() for value in data.get("skills", []) if value and value.strip()]
    extraction.skills = skills
    extraction.education = data.get("education", extraction.education)
    extraction.experience = data.get("experience", extraction.experience)
    extraction.certifications = data.get("certifications", extraction.certifications)
    extraction.summary = data.get("summary", extraction.summary)
    extraction.manually_corrected = True
    extraction.corrected_by = user
    from django.utils import timezone

    extraction.corrected_at = timezone.now()
    extraction.save()
    sync_candidate_skills(extraction.resume.candidate, skills)
    return extraction


def safe_decimal(value):
    try:
        return Decimal(str(value or 0))
    except (InvalidOperation, TypeError, ValueError):
        return Decimal("0")
