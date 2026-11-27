from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect
from rest_framework.permissions import SAFE_METHODS, BasePermission


def is_admin(user):
    return bool(user and user.is_authenticated and (user.is_superuser or user.role == user.ROLE_ADMIN))


def is_recruiter(user):
    return bool(user and user.is_authenticated and (is_admin(user) or user.role == user.ROLE_RECRUITER))


def is_candidate(user):
    return bool(user and user.is_authenticated and user.role == user.ROLE_CANDIDATE)


def user_company(user):
    profile = getattr(user, "recruiter_profile", None)
    return profile.company if profile else None


def can_manage_job(user, job):
    if is_admin(user):
        return True
    if not is_recruiter(user):
        return False
    if job.recruiter_id == user.id:
        return True
    company = user_company(user)
    return bool(company and job.company_id == company.id)


def can_view_resume(user, resume):
    if is_admin(user) or resume.candidate_id == user.id:
        return True
    if not is_recruiter(user):
        return False
    return resume.applications.filter(job__recruiter=user).exists() or resume.applications.filter(job__company=user_company(user)).exists()


def can_view_application(user, application):
    if is_admin(user):
        return True
    if application.candidate_id == user.id:
        return True
    if not is_recruiter(user):
        return False
    return can_manage_job(user, application.job)


def can_view_interview(user, interview):
    if is_admin(user):
        return True
    if interview.interviewer_id == user.id:
        return True
    return can_view_application(user, interview.application)


def can_view_interview_feedback(user, interview):
    if is_admin(user):
        return True
    if not is_recruiter(user):
        return False
    return interview.interviewer_id == user.id or can_manage_job(user, interview.application.job)


def can_view_report(user, report):
    return is_admin(user) or report.is_public or report.generated_by_id == user.id


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(request, *args, **kwargs):
            user = request.user
            if is_admin(user) or user.role in roles:
                return view_func(request, *args, **kwargs)
            if request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "XMLHttpRequest":
                raise PermissionDenied("You do not have permission to perform this action.")
            messages.error(request, "Your role does not allow access to that area.")
            return redirect(user.dashboard_url_name())

        return wrapped

    return decorator


class IsAdminRole(BasePermission):
    def has_permission(self, request, view):
        return is_admin(request.user)


class IsRecruiterOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return is_recruiter(request.user)


class IsCandidateOrAdmin(BasePermission):
    def has_permission(self, request, view):
        return is_candidate(request.user) or is_admin(request.user)


class IsAdminOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in SAFE_METHODS:
            return bool(request.user and request.user.is_authenticated)
        return is_admin(request.user)


class IsJobManagerOrReadOnly(BasePermission):
    def has_permission(self, request, view):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return bool(request.user and request.user.is_authenticated)
        return is_recruiter(request.user)

    def has_object_permission(self, request, view, obj):
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return True
        return can_manage_job(request.user, obj)


class IsResumeOwnerOrRecruiter(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        if is_admin(request.user):
            return True
        if getattr(obj, "candidate_id", None) == request.user.id:
            return True
        if not is_recruiter(request.user):
            return False
        resume = getattr(obj, "resume", None)
        return bool(resume and can_view_resume(request.user, resume))


class IsApplicationParticipant(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        return can_view_application(request.user, obj)


class IsInterviewParticipant(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        return can_view_interview(request.user, obj)


class IsInterviewFeedbackParticipant(BasePermission):
    def has_permission(self, request, view):
        return bool(request.user and request.user.is_authenticated)

    def has_object_permission(self, request, view, obj):
        return can_view_interview_feedback(request.user, obj.interview)
