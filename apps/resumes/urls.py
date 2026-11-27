from django.urls import path

from . import views

app_name = "resumes"

urlpatterns = [
    path("", views.resume_list, name="list"),
    path("upload/", views.resume_upload, name="upload"),
    path("<int:pk>/", views.resume_detail, name="detail"),
    path("<int:pk>/correct/", views.resume_correct, name="correct"),
    path("<int:pk>/delete/", views.resume_delete, name="delete"),
    path("skills/add/", views.skill_add, name="skill_add"),
    path("skills/<int:pk>/delete/", views.skill_delete, name="skill_delete"),
]
