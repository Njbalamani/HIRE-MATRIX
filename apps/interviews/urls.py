from django.urls import path

from . import views

app_name = "interviews"

urlpatterns = [
    path("", views.interview_list, name="list"),
    path("new/", views.interview_schedule, name="schedule"),
    path("<int:pk>/", views.interview_detail, name="detail"),
    path("<int:pk>/feedback/", views.interview_feedback, name="feedback"),
    path("<int:pk>/status/", views.interview_status, name="status"),
    path("<int:pk>/calendar.ics", views.interview_ics, name="ics"),
]
