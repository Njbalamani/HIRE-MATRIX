from rest_framework import permissions, serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.accounts.models import CandidateProfile, Company, RecruiterProfile, User
from apps.core.audit import AuditLoggingMixin
from apps.core.permissions import IsAdminRole, IsCandidateOrAdmin, IsRecruiterOrAdmin


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ("id", "username", "email", "first_name", "last_name", "role", "phone", "location", "headline", "is_active")
        read_only_fields = ("id",)


class CompanySerializer(serializers.ModelSerializer):
    class Meta:
        model = Company
        fields = ("id", "name", "website", "industry", "company_size", "description", "created_at")
        read_only_fields = ("id", "created_at")


class CandidateProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = CandidateProfile
        fields = (
            "id",
            "username",
            "current_title",
            "summary",
            "location",
            "desired_roles",
            "seniority",
            "years_experience",
            "notice_period_days",
            "salary_expectation",
            "source",
            "data_processing_consent",
            "data_deletion_requested",
        )
        read_only_fields = ("id", "username")


class RecruiterProfileSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model = RecruiterProfile
        fields = ("id", "username", "company", "job_title", "can_publish_jobs")
        read_only_fields = ("id", "username", "company")


class UserViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        return User.objects.all().order_by("username")

    @action(detail=False, methods=["get"], permission_classes=[permissions.IsAuthenticated])
    def me(self, request):
        return Response(UserSerializer(request.user).data)


class CompanyViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = CompanySerializer
    permission_classes = [IsRecruiterOrAdmin]

    def get_queryset(self):
        if IsAdminRole().has_permission(self.request, self):
            return Company.objects.all().order_by("name")
        company = getattr(getattr(self.request.user, "recruiter_profile", None), "company", None)
        return Company.objects.filter(pk=company.pk) if company else Company.objects.none()

    def perform_create(self, serializer):
        serializer.save(created_by=self.request.user)


class CandidateProfileViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = CandidateProfileSerializer
    permission_classes = [IsCandidateOrAdmin]

    def get_queryset(self):
        if IsAdminRole().has_permission(self.request, self):
            return CandidateProfile.objects.select_related("user").all()
        return CandidateProfile.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)


class RecruiterProfileViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = RecruiterProfileSerializer
    permission_classes = [IsRecruiterOrAdmin]

    def get_queryset(self):
        if IsAdminRole().has_permission(self.request, self):
            return RecruiterProfile.objects.select_related("user").all()
        return RecruiterProfile.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)
