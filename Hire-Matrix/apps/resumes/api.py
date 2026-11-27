from pathlib import Path

from django.conf import settings
from django.urls import reverse
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.core.audit import AuditLoggingMixin
from apps.core.permissions import IsResumeOwnerOrRecruiter, is_admin, is_candidate
from apps.jobs.models import JobSkill
from apps.resumes.models import CandidateSkill, Resume, ResumeExtraction
from apps.resumes.services import parse_resume


class ResumeExtractionSerializer(serializers.ModelSerializer):
    class Meta:
        model = ResumeExtraction
        fields = ("skills", "education", "experience", "experience_years", "certifications", "summary", "keywords", "confidence", "manually_corrected")


class ResumeSerializer(serializers.ModelSerializer):
    extraction = ResumeExtractionSerializer(read_only=True)
    file_url = serializers.SerializerMethodField()

    class Meta:
        model = Resume
        fields = (
            "id",
            "title",
            "file",
            "file_url",
            "original_name",
            "content_type",
            "size_bytes",
            "status",
            "error_message",
            "parsed_at",
            "is_primary",
            "extraction",
            "created_at",
        )
        read_only_fields = ("id", "original_name", "content_type", "size_bytes", "status", "error_message", "parsed_at", "extraction")

    def validate_file(self, value):
        if Path(value.name).suffix.lower() not in settings.ALLOWED_RESUME_EXTENSIONS:
            raise ValidationError("Upload a PDF, DOCX or TXT file.")
        if value.size > settings.MAX_RESUME_SIZE:
            raise ValidationError("Resume must be 10 MB or smaller.")
        return value

    def get_file_url(self, obj):
        if not obj.file:
            return ""
        return reverse("core:protected_media", args=[obj.file.name])


class CandidateSkillSerializer(serializers.ModelSerializer):
    skill_name = serializers.CharField(source="skill.name", read_only=True)

    class Meta:
        model = CandidateSkill
        fields = ("id", "skill", "skill_name", "source", "proficiency", "years_experience")
        read_only_fields = ("id", "skill_name", "source")


class ResumeViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = ResumeSerializer
    permission_classes = [IsResumeOwnerOrRecruiter]

    def get_queryset(self):
        user = self.request.user
        if is_admin(user):
            return Resume.objects.select_related("extraction").all()
        if is_candidate(user):
            return Resume.objects.filter(candidate=user).select_related("extraction")
        return Resume.objects.filter(applications__job__recruiter=user).distinct().select_related("extraction")

    def perform_create(self, serializer):
        if not is_candidate(self.request.user):
            raise PermissionDenied("Only candidates can upload resumes.")
        upload = self.request.FILES.get("file")
        serializer.save(
            candidate=self.request.user,
            original_name=upload.name if upload else "",
            content_type=upload.content_type if upload else "",
        )

    @action(detail=True, methods=["post"])
    def parse(self, request, pk=None):
        resume = self.get_object()
        if resume.candidate_id != request.user.id and not is_admin(request.user):
            raise PermissionDenied("Only the owner can parse this resume.")
        try:
            extraction = parse_resume(resume)
        except Exception as exc:
            raise ValidationError(str(exc))
        return Response(ResumeExtractionSerializer(extraction).data)


class CandidateSkillViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = CandidateSkillSerializer
    permission_classes = [IsResumeOwnerOrRecruiter]

    def get_queryset(self):
        user = self.request.user
        queryset = CandidateSkill.objects.select_related("skill")
        if is_admin(user):
            return queryset
        return queryset.filter(candidate=user)

    def perform_create(self, serializer):
        serializer.save(candidate=self.request.user, source=CandidateSkill.SOURCE_MANUAL)
