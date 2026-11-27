from django.contrib import admin
from django.urls import include, path

from apps.core import views as core_views

urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/", include("hirematrix.api_urls")),
    path("", include("apps.core.urls", namespace="core")),
    path("accounts/", include("apps.accounts.urls", namespace="accounts")),
    path("jobs/", include("apps.jobs.urls", namespace="jobs")),
    path("resumes/", include("apps.resumes.urls", namespace="resumes")),
    path("applications/", include("apps.applications.urls", namespace="applications")),
    path("interviews/", include("apps.interviews.urls", namespace="interviews")),
    path("analytics/", include("apps.analytics.urls", namespace="analytics")),
]

handler403 = core_views.error_403
handler404 = core_views.error_404
handler500 = core_views.error_500
