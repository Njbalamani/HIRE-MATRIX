from django.urls import path

from . import views

app_name = "applications"

urlpatterns = [
    path("apply/<slug:slug>/", views.apply, name="apply"),
    path("mine/", views.candidate_applications, name="candidate_list"),
    path("recruiter/", views.recruiter_applications, name="recruiter_list"),
    path("<int:pk>/", views.application_detail, name="detail"),
    path("<int:pk>/status/", views.application_status, name="status"),
    path("<int:pk>/match/", views.match_detail, name="match_detail"),
    path("recommendations/", views.recommendations, name="recommendations"),
]
