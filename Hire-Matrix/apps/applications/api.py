from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied, ValidationError
from rest_framework.response import Response

from apps.applications.models import Application, MatchAssessment
from apps.applications.services import build_assessment_payload, recommend_jobs_for_candidate, save_assessment
from apps.core.audit import AuditLoggingMixin
from apps.core.permissions import IsApplicationParticipant, can_manage_job, is_admin, is_candidate, is_recruiter
from apps.jobs.models import JobPosting
from apps.resumes.models import Resume


class ApplicationSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="candidate.display_name", read_only=True)
    job_title = serializers.CharField(source="job.title", read_only=True)

    class Meta:
        model = Application
        fields = (
            "id",
            "candidate",
            "candidate_name",
            "job",
            "job_title",
            "resume",
            "cover_letter",
            "source",
            "status",
            "recruiter_notes",
            "created_at",
            "status_updated_at",
        )
        read_only_fields = ("id", "candidate", "candidate_name", "job_title", "created_at", "status_updated_at")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and not can_manage_job(request.user, instance.job):
            data.pop("recruiter_notes", None)
        return data


class MatchAssessmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = MatchAssessment
        fields = (
            "id",
            "application",
            "score",
            "skill_score",
            "experience_score",
            "education_score",
            "certification_score",
            "similarity_score",
            "matched_skills",
            "missing_skills",
            "relevant_experience",
            "explanation",
            "protected_attributes_ignored",
            "model_version",
            "is_latest",
            "created_at",
        )
        read_only_fields = fields


class ApplicationViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = ApplicationSerializer
    permission_classes = [IsApplicationParticipant]

    def get_queryset(self):
        user = self.request.user
        queryset = Application.objects.select_related("candidate", "job", "resume")
        if is_admin(user):
            return queryset
        if is_candidate(user):
            return queryset.filter(candidate=user)
        return queryset.filter(job__recruiter=user) | queryset.filter(job__company__recruiters__user=user)

    def perform_create(self, serializer):
        if not is_candidate(self.request.user):
            raise PermissionDenied("Only candidates can submit applications.")
        job = serializer.validated_data.get("job")
        if not job or job.status != JobPosting.STATUS_PUBLISHED:
            raise ValidationError("Only published jobs accept applications.")
        resume = serializer.validated_data.get("resume")
        if resume and resume.candidate_id != self.request.user.id:
            raise PermissionDenied("You can only attach your own resume.")
        application = serializer.save(
            candidate=self.request.user,
            source="portal",
            status=Application.STATUS_APPLIED,
            recruiter_notes="",
        )
        self.audit_instance = application
        save_assessment(application, build_assessment_payload(application))

    def perform_update(self, serializer):
        if not can_manage_job(self.request.user, serializer.instance.job):
            raise PermissionDenied("Only the hiring team can update application status.")
        serializer.save()

    @action(detail=True, methods=["post"])
    def refresh_match(self, request, pk=None):
        application = self.get_object()
        assessment = save_assessment(application, build_assessment_payload(application))
        return Response(MatchAssessmentSerializer(assessment).data)

    @action(detail=False, methods=["get"], permission_classes=[IsApplicationParticipant])
    def recommendations(self, request):
        if not is_candidate(request.user):
            raise PermissionDenied("Recommendations are available to candidates.")
        results = []
        for item in recommend_jobs_for_candidate(request.user, limit=10):
            results.append({"job": item["job"].id, "job_title": item["job"].title, "score": item["score"]})
        return Response(results)


class MatchAssessmentViewSet(viewsets.ReadOnlyModelViewSet):
    serializer_class = MatchAssessmentSerializer
    permission_classes = [IsApplicationParticipant]

    def get_queryset(self):
        user = self.request.user
        queryset = MatchAssessment.objects.select_related("application__candidate", "application__job")
        if is_admin(user):
            return queryset
        if is_candidate(user):
            return queryset.filter(application__candidate=user)
        return queryset.filter(application__job__recruiter=user) | queryset.filter(
            application__job__company__recruiters__user=user
        )
