from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.HireMatrixLoginView.as_view(), name="login"),
    path("logout/", views.HireMatrixLogoutView.as_view(), name="logout"),
    path("register/", views.register, name="register"),
    path("profile/", views.profile, name="profile"),
    path("companies/new/", views.company_create, name="company_create"),
    path("users/", views.user_management, name="user_management"),
    path("users/<int:pk>/role/", views.user_role_update, name="user_role_update"),
]
