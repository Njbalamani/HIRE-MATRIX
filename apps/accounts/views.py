from django.contrib import messages
from django.contrib.auth import login as auth_login
from django.contrib.auth.views import LoginView, LogoutView
from django.shortcuts import get_object_or_404, redirect, render
from django.views import View

from apps.accounts.forms import AccountProfileForm, CandidateProfileForm, CompanyForm, RecruiterProfileForm, RegistrationForm
from apps.accounts.models import CandidateProfile, Company, RecruiterProfile, User
from apps.core.audit import record_audit
from apps.core.permissions import is_admin, role_required


class HireMatrixLoginView(LoginView):
    template_name = "auth/login.html"
    redirect_authenticated_user = True


class HireMatrixLogoutView(LogoutView):
    next_page = "core:landing"


def register(request):
    if request.user.is_authenticated:
        return redirect(request.user.dashboard_url_name())
    if request.method == "POST":
        form = RegistrationForm(request.POST)
        if form.is_valid():
            user = form.save()
            auth_login(request, user)
            messages.success(request, f"Welcome to HireMatrix, {user.display_name}.")
            return redirect(user.dashboard_url_name())
    else:
        form = RegistrationForm()
    return render(request, "auth/register.html", {"form": form})


@role_required("candidate", "recruiter")
def profile(request):
    user = request.user
    profile_form = AccountProfileForm(request.POST or None, instance=user)
    detail_form = None
    if user.role == user.ROLE_CANDIDATE:
        detail, _ = CandidateProfile.objects.get_or_create(user=user)
        detail_form = CandidateProfileForm(request.POST or None, instance=detail)
    else:
        detail, _ = RecruiterProfile.objects.get_or_create(user=user)
        detail_form = RecruiterProfileForm(request.POST or None, instance=detail)

    if request.method == "POST" and profile_form.is_valid() and detail_form.is_valid():
        profile_form.save()
        detail_form.save()
        record_audit(request, "profile.updated", user)
        messages.success(request, "Profile updated.")
        return redirect("accounts:profile")

    return render(request, "auth/profile.html", {"profile_form": profile_form, "detail_form": detail_form})


@role_required("recruiter")
def company_create(request):
    if request.method == "POST":
        form = CompanyForm(request.POST, request.FILES)
        if form.is_valid():
            company = form.save(commit=False)
            company.created_by = request.user
            company.save()
            recruiter = getattr(request.user, "recruiter_profile", None)
            if recruiter and not recruiter.company:
                recruiter.company = company
                recruiter.save(update_fields=["company", "updated_at"])
            record_audit(request, "company.created", company)
            messages.success(request, "Company profile created.")
            return redirect("core:recruiter_dashboard")
    else:
        form = CompanyForm()
    return render(request, "auth/company_form.html", {"form": form})


@role_required("admin")
def user_management(request):
    users = User.objects.select_related("candidate_profile", "recruiter_profile").order_by("username")
    query = request.GET.get("q", "").strip()
    if query:
        users = users.filter(username__icontains=query) | users.filter(email__icontains=query)
    return render(request, "auth/user_management.html", {"users": users, "query": query, "roles": User.ROLE_CHOICES})


@role_required("admin")
def user_role_update(request, pk):
    if request.method != "POST":
        return redirect("accounts:user_management")
    target = get_object_or_404(User, pk=pk)
    role = request.POST.get("role")
    if role not in dict(User.ROLE_CHOICES):
        messages.error(request, "Invalid role.")
    elif target.pk == request.user.pk and role != User.ROLE_ADMIN:
        messages.error(request, "Administrators cannot demote their own account.")
    else:
        previous = target.role
        target.role = role
        target.is_staff = role == User.ROLE_ADMIN or target.is_superuser
        target.save(update_fields=["role", "is_staff"])
        if role == User.ROLE_CANDIDATE:
            CandidateProfile.objects.get_or_create(user=target)
        if role == User.ROLE_RECRUITER:
            RecruiterProfile.objects.get_or_create(user=target)
        record_audit(request, "user.role_changed", target, {"from": previous, "to": role})
        messages.success(request, f"Role updated to {target.get_role_display()}.")
    return redirect("accounts:user_management")


class UserManagementView(View):
    def dispatch(self, request, *args, **kwargs):
        if not is_admin(request.user):
            messages.error(request, "Administrator access required.")
            return redirect(request.user.dashboard_url_name() if request.user.is_authenticated else "accounts:login")
        return super().dispatch(request, *args, **kwargs)

    def get(self, request):
        return user_management(request)
