from django.urls import path

from . import views

app_name = "jobs"

urlpatterns = [
    path("", views.job_list, name="list"),
    path("new/", views.job_create, name="create"),
    path("<slug:slug>/", views.job_detail, name="detail"),
    path("<slug:slug>/edit/", views.job_edit, name="edit"),
    path("<slug:slug>/status/<str:status>/", views.job_status, name="status"),
]
