from rest_framework import serializers, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.analytics.services import build_report_payload
from apps.core.audit import AuditLoggingMixin
from apps.core.models import Report
from apps.core.permissions import IsAdminRole, IsRecruiterOrAdmin, is_admin


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = Report
        fields = ("id", "name", "report_type", "parameters", "payload", "is_public", "created_at")
        read_only_fields = ("id", "payload", "created_at")


class ReportViewSet(AuditLoggingMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = ReportSerializer
    permission_classes = [IsRecruiterOrAdmin]

    def get_queryset(self):
        if IsAdminRole().has_permission(self.request, self):
            return Report.objects.all().order_by("-created_at")
        return Report.objects.filter(generated_by=self.request.user).order_by("-created_at")

    @action(detail=False, methods=["post"])
    def generate(self, request):
        report_type = request.data.get("report_type", "overview")
        company_id = request.data.get("company_id")
        try:
            company_id = int(company_id) if company_id else None
        except (TypeError, ValueError):
            company_id = None
        if not is_admin(request.user):
            company = getattr(getattr(request.user, "recruiter_profile", None), "company", None)
            company_id = company.id if company else None
        scope_user = None if is_admin(request.user) else request.user
        payload = build_report_payload(report_type, company_id=company_id, user=scope_user)
        report = Report.objects.create(
            name=f"{report_type.replace('_', ' ').title()} report",
            report_type=report_type,
            generated_by=request.user,
            parameters={"company_id": company_id},
            payload=payload,
        )
        return Response(ReportSerializer(report).data, status=201)
