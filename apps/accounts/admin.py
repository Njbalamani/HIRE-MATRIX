from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import CandidateProfile, Company, RecruiterProfile, User


@admin.register(User)
class HireMatrixUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (("HireMatrix", {"fields": ("role", "phone", "location", "headline", "timezone")}),)
    list_display = ("username", "email", "role", "first_name", "last_name", "is_active", "is_staff")
    list_filter = UserAdmin.list_filter + ("role",)


admin.site.register(Company)
admin.site.register(CandidateProfile)
admin.site.register(RecruiterProfile)
