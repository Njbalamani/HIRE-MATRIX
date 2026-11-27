from django.urls import include, path
from rest_framework.authtoken.views import obtain_auth_token
from rest_framework.routers import DefaultRouter

from apps.accounts.api import CandidateProfileViewSet, CompanyViewSet, RecruiterProfileViewSet, UserViewSet
from apps.analytics.api import ReportViewSet
from apps.applications.api import ApplicationViewSet, MatchAssessmentViewSet
from apps.interviews.api import InterviewFeedbackViewSet, InterviewScheduleViewSet
from apps.jobs.api import JobPostingViewSet, JobSkillViewSet
from apps.resumes.api import CandidateSkillViewSet, ResumeViewSet

router = DefaultRouter()
router.register("users", UserViewSet, basename="api-users")
router.register("companies", CompanyViewSet, basename="api-companies")
router.register("candidate-profiles", CandidateProfileViewSet, basename="api-candidate-profiles")
router.register("recruiter-profiles", RecruiterProfileViewSet, basename="api-recruiter-profiles")
router.register("job-skills", JobSkillViewSet, basename="api-job-skills")
router.register("jobs", JobPostingViewSet, basename="api-jobs")
router.register("resumes", ResumeViewSet, basename="api-resumes")
router.register("candidate-skills", CandidateSkillViewSet, basename="api-candidate-skills")
router.register("applications", ApplicationViewSet, basename="api-applications")
router.register("matches", MatchAssessmentViewSet, basename="api-matches")
router.register("interviews", InterviewScheduleViewSet, basename="api-interviews")
router.register("interview-feedback", InterviewFeedbackViewSet, basename="api-interview-feedback")
router.register("reports", ReportViewSet, basename="api-reports")

urlpatterns = [
    path("token/", obtain_auth_token, name="api-token"),
    path("", include(router.urls)),
]
