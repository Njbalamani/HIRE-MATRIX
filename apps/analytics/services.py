from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg, Count, Q
from django.utils import timezone

from apps.accounts.models import CandidateProfile, Company, RecruiterProfile, User
from apps.applications.models import Application, MatchAssessment
from apps.core.models import AuditLog, Report
from apps.interviews.models import InterviewSchedule
from apps.jobs.models import JobPosting

SHORTLIST_STATUSES = {
    Application.STATUS_SHORTLISTED,
    Application.STATUS_INTERVIEW,
    Application.STATUS_OFFER,
    Application.STATUS_HIRED,
}


def _number(value):
    return round(float(value or 0), 2)


def _managed_applications(user=None, company_id=None):
    queryset = Application.objects.all()
    if company_id:
        return queryset.filter(job__company_id=company_id)
    if not user:
        return queryset
    if user.is_superuser or user.role == user.ROLE_ADMIN:
        return queryset
    company = getattr(getattr(user, "recruiter_profile", None), "company", None)
    return queryset.filter(Q(job__recruiter=user) | Q(job__company=company))


def _managed_jobs(user=None, company_id=None):
    queryset = JobPosting.objects.all()
    if company_id:
        return queryset.filter(company_id=company_id)
    if not user:
        return queryset
    if user.is_superuser or user.role == user.ROLE_ADMIN:
        return queryset
    company = getattr(getattr(user, "recruiter_profile", None), "company", None)
    return queryset.filter(Q(recruiter=user) | Q(company=company))


def pipeline_counts(applications):
    return {label: applications.filter(status=value).count() for value, label in Application.STATUS_CHOICES}


def application_trend(applications, days=14):
    today = timezone.localdate()
    result = []
    for offset in range(days - 1, -1, -1):
        day = today - timedelta(days=offset)
        result.append({"date": day.isoformat(), "count": applications.filter(created_at__date=day).count()})
    return result


def time_to_hire(applications):
    hired = applications.filter(status=Application.STATUS_HIRED, job__published_at__isnull=False, status_updated_at__isnull=False)
    durations = [
        (item.status_updated_at - item.job.published_at).total_seconds() / 86400
        for item in hired
        if item.status_updated_at >= item.job.published_at
    ]
    return _number(sum(durations) / len(durations)) if durations else 0.0


def source_wise_applications(applications):
    rows = applications.values("source").annotate(total=Count("id")).order_by("-total")
    return [{"source": row["source"] or "unknown", "total": row["total"]} for row in rows]


def recruitment_funnel(applications):
    total = applications.count()
    shortlisted = applications.filter(status__in=SHORTLIST_STATUSES).count()
    interviewed = applications.filter(status__in={Application.STATUS_INTERVIEW, Application.STATUS_OFFER, Application.STATUS_HIRED}).count()
    offers = applications.filter(status__in={Application.STATUS_OFFER, Application.STATUS_HIRED}).count()
    hired = applications.filter(status=Application.STATUS_HIRED).count()
    return [
        {"stage": "Applied", "count": total},
        {"stage": "Shortlisted", "count": shortlisted},
        {"stage": "Interviewed", "count": interviewed},
        {"stage": "Offered", "count": offers},
        {"stage": "Hired", "count": hired},
    ]


def job_performance(company_id=None, user=None):
    jobs = _managed_jobs(user=user, company_id=company_id).prefetch_related("applications")
    results = []
    for job in jobs:
        applications = job.applications.all()
        total = applications.count()
        shortlisted = applications.filter(status__in=SHORTLIST_STATUSES).count()
        results.append(
            {
                "job_id": job.id,
                "title": job.title,
                "status": job.status,
                "applications": total,
                "shortlisted": shortlisted,
                "shortlist_rate": _number((shortlisted / total) * 100) if total else 0.0,
                "hired": applications.filter(status=Application.STATUS_HIRED).count(),
                "days_open": job.days_open,
            }
        )
    return results


def recruiter_metrics(user=None, company_id=None):
    jobs = _managed_jobs(user=user, company_id=company_id)
    applications = _managed_applications(user=user, company_id=company_id)
    interviews = InterviewSchedule.objects.filter(application__in=applications)
    return {
        "active_jobs": jobs.filter(status=JobPosting.STATUS_PUBLISHED).count(),
        "total_jobs": jobs.count(),
        "total_applications": applications.count(),
        "shortlisted": applications.filter(status__in=SHORTLIST_STATUSES).count(),
        "interviews_scheduled": interviews.filter(status=InterviewSchedule.STATUS_SCHEDULED).count(),
        "positions_filled": applications.filter(status=Application.STATUS_HIRED).count(),
        "time_to_hire_days": time_to_hire(applications),
    }


def recruiter_snapshot(user):
    applications = _managed_applications(user=user)
    jobs = _managed_jobs(user=user)
    metrics = recruiter_metrics(user=user)
    metrics["recent_applications"] = applications.select_related("candidate", "job")[:8]
    metrics["active_jobs_list"] = jobs.filter(status=JobPosting.STATUS_PUBLISHED).select_related("company")[:6]
    metrics["upcoming_interviews"] = (
        InterviewSchedule.objects.filter(application__in=applications, status=InterviewSchedule.STATUS_SCHEDULED)
        .select_related("application__candidate", "application__job", "interviewer")
        .order_by("scheduled_at")[:6]
    )
    metrics["trend"] = application_trend(applications)
    metrics["funnel"] = recruitment_funnel(applications)
    return metrics


def candidate_snapshot(user):
    applications = user.applications.select_related("job__company").order_by("-created_at")
    interviews = InterviewSchedule.objects.filter(application__candidate=user).select_related("application__job", "interviewer")
    average = MatchAssessment.objects.filter(application__candidate=user, is_latest=True).aggregate(avg=Avg("score"))["avg"]
    return {
        "applications": applications[:8],
        "application_count": applications.count(),
        "interview_count": interviews.count(),
        "upcoming_interviews": interviews.filter(status=InterviewSchedule.STATUS_SCHEDULED).order_by("scheduled_at")[:5],
        "average_match": _number(average),
        "resume_count": user.resumes.count(),
    }


def admin_snapshot():
    return {
        "users": User.objects.count(),
        "candidates": CandidateProfile.objects.count(),
        "recruiters": RecruiterProfile.objects.count(),
        "companies": Company.objects.count(),
        "jobs": JobPosting.objects.count(),
        "applications": Application.objects.count(),
        "reports": Report.objects.count(),
        "audit_events": AuditLog.objects.count(),
        "status_distribution": pipeline_counts(Application.objects.all()),
        "application_trend": application_trend(Application.objects.all(), days=30),
    }


def build_report_payload(report_type, company_id=None, user=None):
    applications = _managed_applications(user=user, company_id=company_id)
    if report_type == "pipeline":
        return {"pipeline": pipeline_counts(applications), "funnel": recruitment_funnel(applications)}
    if report_type == "job_performance":
        return {"jobs": job_performance(user=user, company_id=company_id)}
    if report_type == "trends":
        return {"trend": application_trend(applications, days=30), "sources": source_wise_applications(applications)}
    if report_type == "time_to_hire":
        return {"time_to_hire_days": time_to_hire(applications)}
    return {
        "metrics": recruiter_metrics(user=user, company_id=company_id),
        "funnel": recruitment_funnel(applications),
        "sources": source_wise_applications(applications),
    }
