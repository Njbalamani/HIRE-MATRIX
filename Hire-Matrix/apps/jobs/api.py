from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.core.audit import AuditLoggingMixin
from apps.core.permissions import IsAdminOrReadOnly, IsJobManagerOrReadOnly, can_manage_job, is_admin
from apps.jobs.models import JobPosting, JobRequirement, JobSkill


class JobSkillSerializer(serializers.ModelSerializer):
    class Meta:
        model = JobSkill
        fields = ("id", "name", "slug", "category")


class JobRequirementSerializer(serializers.ModelSerializer):
    skill = JobSkillSerializer(read_only=True)

    class Meta:
        model = JobRequirement
        fields = ("skill", "importance", "weight")


class JobPostingSerializer(serializers.ModelSerializer):
    requirements = JobRequirementSerializer(many=True, read_only=True)
    company_name = serializers.CharField(source="company.name", read_only=True)
    skill_ids = serializers.PrimaryKeyRelatedField(queryset=JobSkill.objects.all(), many=True, source="skills", write_only=True, required=False)

    class Meta:
        model = JobPosting
        fields = (
            "id",
            "title",
            "slug",
            "company",
            "company_name",
            "recruiter",
            "description",
            "responsibilities",
            "location",
            "employment_type",
            "work_mode",
            "seniority",
            "experience_min_years",
            "experience_max_years",
            "salary_min",
            "salary_max",
            "status",
            "published_at",
            "closes_at",
            "views_count",
            "requirements",
            "skill_ids",
        )
        read_only_fields = ("id", "slug", "published_at", "views_count", "requirements")


class JobSkillViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    queryset = JobSkill.objects.all().order_by("name")
    serializer_class = JobSkillSerializer
    permission_classes = [IsAdminOrReadOnly]


class JobPostingViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = JobPostingSerializer
    permission_classes = [IsJobManagerOrReadOnly]

    def get_queryset(self):
        queryset = JobPosting.objects.select_related("company").prefetch_related("requirements__skill")
        user = self.request.user
        if not (user.is_authenticated and (user.is_superuser or user.role in {user.ROLE_RECRUITER, user.ROLE_ADMIN})):
            queryset = queryset.filter(status=JobPosting.STATUS_PUBLISHED)
        query = self.request.query_params.get("q")
        if query:
            queryset = queryset.filter(title__icontains=query)
        skill = self.request.query_params.get("skill")
        if skill:
            queryset = queryset.filter(requirements__skill__name__icontains=skill).distinct()
        location = self.request.query_params.get("location")
        if location:
            queryset = queryset.filter(location__icontains=location)
        return queryset.order_by("-published_at", "-created_at")

    def perform_create(self, serializer):
        user = self.request.user
        company = getattr(getattr(user, "recruiter_profile", None), "company", None)
        if is_admin(user):
            serializer.save(recruiter=user)
            return
        if not company:
            raise ValidationError("A company profile is required before creating jobs.")
        serializer.save(company=company, recruiter=user)

    def perform_update(self, serializer):
        if not can_manage_job(self.request.user, serializer.instance):
            raise PermissionDenied("You cannot manage this job.")
        serializer.save()

    @action(detail=True, methods=["post"])
    def publish(self, request, pk=None):
        job = self.get_object()
        if not can_manage_job(request.user, job):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("You cannot manage this job.")
        job.status = JobPosting.STATUS_PUBLISHED
        job.save(update_fields=["status", "published_at", "updated_at"])
        return Response({"status": job.status})

    @action(detail=True, methods=["post"])
    def close(self, request, pk=None):
        job = self.get_object()
        if not can_manage_job(request.user, job):
            from rest_framework.exceptions import PermissionDenied

            raise PermissionDenied("You cannot manage this job.")
        job.status = JobPosting.STATUS_CLOSED
        job.save(update_fields=["status", "updated_at"])
        return Response({"status": job.status})
