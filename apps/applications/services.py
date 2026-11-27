import math
import re
from decimal import Decimal, ROUND_HALF_UP

from django.conf import settings
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from apps.applications.models import Application, MatchAssessment
from apps.resumes.models import CandidateSkill
from apps.resumes.services import DEGREE_PATTERN, normalize_text

PROTECTED_PATTERNS = [
    r"\bdate of birth\b[\s:;-]*(?:\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{1,2},?\s+\d{4}|\d{1,4})",
    r"\bbirthday\b[\s:;-]*(?:\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{1,2},?\s+\d{4}|\d{1,4})",
    r"\bborn\b[\s:;-]*(?:\d{1,2}\s+\w+\s+\d{4}|\w+\s+\d{1,2},?\s+\d{4}|\d{1,4})",
    r"\bage\b[\s:;-]*\d{1,3}",
    r"\b(gender|sex|race|ethnicity|religion|marital status|pregnan\w*|disabilit\w*|nationality|sexual orientation)\b[\s:;-]*(?:\w+\s+)?\w+",
    r"\b(male|female|non-binary|single|married|divorced)\b",
    r"\b(he|she|his|her)\b",
]
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s().-]{7,}\d)")
CERTIFICATION_TERMS = ("certified", "certification", "certificate", "pmp", "scrum master", "cka", "aws", "azure", "gcp")
IMPORTANCE_WEIGHTS = {"required": 1.0, "preferred": 0.6, "bonus": 0.3}


def decimal_value(value):
    return Decimal(str(value or 0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def sanitize_for_matching(text, names=None):
    cleaned = normalize_text(text or "")
    cleaned = EMAIL_PATTERN.sub(" ", cleaned)
    cleaned = PHONE_PATTERN.sub(" ", cleaned)
    for pattern in PROTECTED_PATTERNS:
        cleaned = re.sub(pattern, " ", cleaned, flags=re.IGNORECASE)
    for value in names or []:
        value = str(value or "").strip()
        if not value:
            continue
        cleaned = re.sub(rf"\b{re.escape(value)}\b", " ", cleaned, flags=re.IGNORECASE)
        for token in value.split():
            if len(token) >= 3 and not token.isdigit():
                cleaned = re.sub(rf"\b{re.escape(token)}\b", " ", cleaned, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", cleaned).strip()


def candidate_job_text(candidate, job, resume):
    parts = [job.title, job.description, job.responsibilities]
    if resume:
        extraction = getattr(resume, "extraction", None)
        parts.extend([resume.raw_text, extraction.summary if extraction else ""])
    profile = getattr(candidate, "candidate_profile", None)
    if profile:
        parts.append(profile.summary)
    names = (candidate.first_name, candidate.last_name, candidate.username, getattr(candidate, "display_name", ""))
    return sanitize_for_matching(" \n ".join(parts), names=names)


def token_similarity(left, right):
    left_tokens = set(re.findall(r"[a-z0-9+#.]+", left.lower()))
    right_tokens = set(re.findall(r"[a-z0-9+#.]+", right.lower()))
    if not left_tokens or not right_tokens:
        return 0.0
    return len(left_tokens & right_tokens) / len(left_tokens | right_tokens)


def semantic_similarity(left, right):
    if not left.strip() or not right.strip():
        return 0.0
    try:
        vectorizer = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=5000)
        matrix = vectorizer.fit_transform([left, right])
        score = cosine_similarity(matrix[0:1], matrix[1:2])[0][0]
        return max(0.0, min(1.0, float(score)))
    except Exception:
        return token_similarity(left, right)


def candidate_skill_names(candidate, resume):
    names = set()
    for record in CandidateSkill.objects.filter(candidate=candidate).select_related("skill"):
        names.add(record.skill.name.strip().lower())
    extraction = getattr(resume, "extraction", None) if resume else None
    if extraction:
        names.update(str(value).strip().lower() for value in extraction.skills)
    return names


def skills_align(candidate_skill, required_skill):
    if candidate_skill == required_skill:
        return True
    if len(candidate_skill) < 4 or len(required_skill) < 4:
        return False
    return candidate_skill in required_skill or required_skill in candidate_skill


def skill_assessment(job, candidate_skills):
    requirements = job.requirements.select_related("skill")
    matched = []
    missing = []
    earned = 0.0
    total = 0.0
    for requirement in requirements:
        name = requirement.skill.name.strip().lower()
        weight = float(requirement.weight or 1) * IMPORTANCE_WEIGHTS.get(requirement.importance, 1.0)
        total += weight
        if any(skills_align(name, value) for value in candidate_skills):
            earned += weight
            matched.append({"skill": requirement.skill.name, "importance": requirement.importance, "weight": weight})
        else:
            missing.append({"skill": requirement.skill.name, "importance": requirement.importance, "weight": weight})
    score = 100.0 if total == 0 else (earned / total) * 100
    return decimal_value(score), matched, missing


def experience_assessment(job, candidate, resume):
    extraction = getattr(resume, "extraction", None) if resume else None
    profile = getattr(candidate, "candidate_profile", None)
    candidate_years = (profile.years_experience if profile else 0) or (extraction.experience_years if extraction else 0) or 0
    required = job.experience_min_years or 0
    if not required:
        return decimal_value(75), candidate_years
    if candidate_years >= required:
        target = job.experience_max_years or required
        if target > required:
            score = 85 + min(15, ((candidate_years - required) / (target - required)) * 15)
        else:
            score = 100
    else:
        score = max(0, (candidate_years / required) * 100)
    return decimal_value(score), candidate_years


def education_assessment(job, resume):
    extraction = getattr(resume, "extraction", None) if resume else None
    job_requires_degree = bool(DEGREE_PATTERN.search(job.description or ""))
    if not job_requires_degree:
        return decimal_value(70)
    if not extraction:
        return decimal_value(20)
    education_text = " ".join(str(item) for item in extraction.education)
    return decimal_value(100 if DEGREE_PATTERN.search(education_text) else 25)


def certification_assessment(job, resume):
    extraction = getattr(resume, "extraction", None) if resume else None
    job_text = f"{job.description} {job.title}".lower()
    requires_cert = any(term in job_text for term in CERTIFICATION_TERMS)
    if not requires_cert:
        return decimal_value(70)
    if not extraction:
        return decimal_value(20)
    cert_text = " ".join(str(item) for item in extraction.certifications).lower()
    return decimal_value(100 if any(term in cert_text for term in CERTIFICATION_TERMS) else 25)


def relevant_experience(resume, candidate_skills):
    extraction = getattr(resume, "extraction", None) if resume else None
    if not extraction:
        return []
    results = []
    for item in extraction.experience[:6]:
        context = str(item.get("context", item.get("role", ""))).lower()
        hits = [name for name in candidate_skills if name in context]
        if hits:
            results.append({"role": item.get("role", ""), "matched_skills": hits[:8]})
    return results[:5]


def build_explanation(matched, missing, experience_years, required_years, score, similarity):
    lines = [
        f"Skills alignment contributed 40% of the score; {len(matched)} posted skill requirements were evidenced.",
        f"Experience alignment contributed 20%; {experience_years} years were compared with a {required_years}-year minimum.",
        f"Textual relevance contributed 20% with a normalized similarity of {float(similarity):.1f}%.",
        "Education and certifications each contributed 10% where the posting specified them.",
    ]
    if missing:
        names = ", ".join(item["skill"] for item in missing[:8])
        lines.append(f"Skill gaps to discuss with the candidate: {names}.")
    else:
        lines.append("No missing posted skills were detected from the supplied resume data.")
    lines.append("This score is explanatory only. It does not reject, shortlist, hire, or replace human review.")
    return lines


def build_payload(candidate, job, resume=None):
    candidate_skills = candidate_skill_names(candidate, resume)
    skill_score, matched, missing = skill_assessment(job, candidate_skills)
    experience_score, candidate_years = experience_assessment(job, candidate, resume)
    education_score = education_assessment(job, resume)
    certification_score = certification_assessment(job, resume)
    left = candidate_job_text(candidate, job, resume)
    right = sanitize_for_matching(f"{job.title} {job.description} {job.responsibilities}")
    similarity = decimal_value(semantic_similarity(left, right) * 100)
    total = (
        Decimal(skill_score) * Decimal("0.40")
        + Decimal(experience_score) * Decimal("0.20")
        + Decimal(education_score) * Decimal("0.10")
        + Decimal(certification_score) * Decimal("0.10")
        + Decimal(similarity) * Decimal("0.20")
    )
    return {
        "score": decimal_value(total),
        "skill_score": skill_score,
        "experience_score": experience_score,
        "education_score": education_score,
        "certification_score": certification_score,
        "similarity_score": similarity,
        "matched_skills": matched,
        "missing_skills": missing,
        "relevant_experience": relevant_experience(resume, candidate_skills),
        "explanation": build_explanation(matched, missing, candidate_years, job.experience_min_years, total, similarity),
        "protected_attributes_ignored": [
            "age and date of birth",
            "gender and sex",
            "race and ethnicity",
            "religion",
            "marital and pregnancy status",
            "disability",
            "nationality",
            "names, emails and phone numbers",
        ],
        "model_version": settings.AI_MODEL_VERSION,
    }


def build_assessment_payload(application):
    return build_payload(application.candidate, application.job, application.resume)


def save_assessment(application, payload):
    MatchAssessment.objects.filter(application=application, is_latest=True).update(is_latest=False)
    return MatchAssessment.objects.create(application=application, is_latest=True, **payload)


def recommend_jobs_for_candidate(candidate, limit=5):
    from apps.jobs.models import JobPosting

    resume = candidate.resumes.filter(is_primary=True).first() or candidate.resumes.filter(status="parsed").first()
    jobs = JobPosting.objects.filter(status=JobPosting.STATUS_PUBLISHED).select_related("company").prefetch_related("requirements__skill")
    results = []
    for job in jobs:
        payload = build_payload(candidate, job, resume)
        results.append(
            {
                "job": job,
                "score": payload["score"],
                "matched_skills": payload["matched_skills"],
                "missing_skills": payload["missing_skills"],
                "explanation": payload["explanation"],
            }
        )
    results.sort(key=lambda item: float(item["score"]), reverse=True)
    return results[:limit]
