from datetime import timezone as dt_timezone

from django.db.models import Q
from django.http import HttpResponse
from django.utils import timezone
from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response

from apps.applications.models import Application
from apps.core.audit import AuditLoggingMixin
from apps.core.permissions import (
    IsInterviewFeedbackParticipant,
    IsInterviewParticipant,
    can_manage_job,
    can_view_interview_feedback,
    is_admin,
    is_candidate,
    is_recruiter,
)
from apps.interviews.models import InterviewFeedback, InterviewSchedule


class InterviewFeedbackSerializer(serializers.ModelSerializer):
    interviewer_name = serializers.CharField(source="interviewer.display_name", read_only=True)

    class Meta:
        model = InterviewFeedback
        fields = (
            "id",
            "interview",
            "interviewer",
            "interviewer_name",
            "rating",
            "technical_score",
            "communication_score",
            "strengths",
            "concerns",
            "recommendation",
            "submitted_at",
        )
        read_only_fields = ("id", "interviewer_name", "submitted_at")


class InterviewScheduleSerializer(serializers.ModelSerializer):
    candidate_name = serializers.CharField(source="application.candidate.display_name", read_only=True)
    job_title = serializers.CharField(source="application.job.title", read_only=True)
    feedback = InterviewFeedbackSerializer(many=True, read_only=True)

    class Meta:
        model = InterviewSchedule
        fields = (
            "id",
            "application",
            "candidate_name",
            "job_title",
            "interviewer",
            "round",
            "scheduled_at",
            "duration_minutes",
            "location",
            "meeting_link",
            "status",
            "notes",
            "feedback",
            "created_at",
        )
        read_only_fields = ("id", "candidate_name", "job_title", "feedback", "created_at")

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = self.context.get("request")
        if request is not None and not can_view_interview_feedback(request.user, instance):
            data.pop("feedback", None)
            data.pop("notes", None)
        return data


class InterviewScheduleViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = InterviewScheduleSerializer
    permission_classes = [IsInterviewParticipant]

    def get_queryset(self):
        user = self.request.user
        queryset = InterviewSchedule.objects.select_related("application__candidate", "application__job", "interviewer")
        if is_admin(user):
            return queryset
        if is_candidate(user):
            return queryset.filter(application__candidate=user)
        return queryset.filter(application__in=Application.objects.filter(job__recruiter=user)) | queryset.filter(interviewer=user)

    def perform_create(self, serializer):
        application = serializer.validated_data.get("application")
        if not application or not can_manage_job(self.request.user, application.job):
            raise PermissionDenied("Only the hiring team can schedule interviews.")
        schedule = serializer.save(created_by=self.request.user)
        schedule.application.mark_status(Application.STATUS_INTERVIEW)

    def perform_update(self, serializer):
        schedule = serializer.instance
        if not can_manage_job(self.request.user, schedule.application.job):
            raise PermissionDenied("Only the hiring team can update interviews.")
        schedule = serializer.save()
        if timezone.is_naive(schedule.scheduled_at):
            schedule.scheduled_at = timezone.make_aware(schedule.scheduled_at, timezone.get_current_timezone())
            schedule.save(update_fields=["scheduled_at", "updated_at"])

    @action(detail=True, methods=["get"])
    def calendar(self, request, pk=None):
        schedule = self.get_object()
        start = schedule.scheduled_at.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        end = schedule.end_time.astimezone(dt_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        body = "\r\n".join(
            [
                "BEGIN:VCALENDAR",
                "VERSION:2.0",
                "PRODID:-//HireMatrix//Interview Schedule//EN",
                "BEGIN:VEVENT",
                f"UID:{schedule.pk}@hirematrix.local",
                f"DTSTAMP:{timezone.now().astimezone(dt_timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
                f"DTSTART:{start}",
                f"DTEND:{end}",
                f"SUMMARY:{schedule.round.title()} interview",
                "END:VEVENT",
                "END:VCALENDAR",
            ]
        )
        response = HttpResponse(body, content_type="text/calendar; charset=utf-8")
        response["Content-Disposition"] = f'attachment; filename="hirematrix-interview-{schedule.pk}.ics"'
        return response


class InterviewFeedbackViewSet(AuditLoggingMixin, viewsets.ModelViewSet):
    serializer_class = InterviewFeedbackSerializer
    permission_classes = [IsInterviewFeedbackParticipant]

    def get_queryset(self):
        user = self.request.user
        queryset = InterviewFeedback.objects.select_related("interview", "interviewer")
        if is_admin(user):
            return queryset
        if is_candidate(user):
            return queryset.none()
        return queryset.filter(
            Q(interview__interviewer=user)
            | Q(interview__application__job__recruiter=user)
            | Q(interview__application__job__company__recruiters__user=user)
        ).distinct()

    def perform_create(self, serializer):
        interview = serializer.validated_data.get("interview")
        if not is_recruiter(self.request.user) or not interview or not can_manage_job(self.request.user, interview.application.job):
            raise PermissionDenied("Only the hiring team can provide interview feedback.")
        serializer.save(interviewer=self.request.user)

    def perform_update(self, serializer):
        if serializer.instance.interviewer_id != self.request.user.id and not is_admin(self.request.user):
            raise PermissionDenied("Only the interviewer can edit this feedback.")
        serializer.save()
