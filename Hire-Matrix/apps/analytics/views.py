from django.contrib import messages
from django.http import Http404, JsonResponse
from django.shortcuts import redirect, render

from apps.analytics.services import build_report_payload, recruiter_metrics
from apps.core.audit import record_audit
from apps.core.models import Report
from apps.core.permissions import is_admin, role_required


def report_scope(request, source="GET"):
    data = request.GET if source == "GET" else request.POST
    company = getattr(getattr(request.user, "recruiter_profile", None), "company", None)
    if not is_admin(request.user):
        return request.user, company.id if company else None
    raw = data.get("company_id")
    try:
        return None, int(raw) if raw else None
    except (TypeError, ValueError):
        return None, None


@role_required("recruiter")
def analytics_dashboard(request):
    user, company_id = report_scope(request)
    trend_payload = build_report_payload("trends", company_id=company_id, user=user)
    pipeline_payload = build_report_payload("pipeline", company_id=company_id, user=user)
    reports = Report.objects.all() if is_admin(request.user) else Report.objects.filter(generated_by=request.user)
    context = {
        "metrics": recruiter_metrics(user=user, company_id=company_id),
        "funnel": pipeline_payload["funnel"],
        "trend": trend_payload["trend"][-14:],
        "sources": trend_payload["sources"],
        "pipeline": pipeline_payload["pipeline"],
        "reports": reports[:10],
    }
    return render(request, "analytics/dashboard.html", context)


@role_required("recruiter")
def report_create(request):
    if request.method == "POST":
        report_type = request.POST.get("report_type", "overview")
        user, company_id = report_scope(request, source="POST")
        payload = build_report_payload(report_type, company_id=company_id, user=user)
        report = Report.objects.create(
            name=f"{report_type.replace('_', ' ').title()} report",
            report_type=report_type,
            generated_by=request.user,
            parameters={"company_id": company_id},
            payload=payload,
        )
        record_audit(request, "report.generated", report, {"report_type": report_type})
        messages.success(request, "Report generated.")
        return redirect("analytics:report_detail", report.pk)
    return render(request, "analytics/report_form.html")


@role_required("recruiter")
def report_detail(request, pk):
    report = Report.objects.filter(pk=pk).first()
    if not report:
        raise Http404
    if not is_admin(request.user) and report.generated_by_id != request.user.id:
        raise Http404
    return render(request, "analytics/report_detail.html", {"report": report})


@role_required("recruiter")
def report_json(request, pk):
    report = Report.objects.filter(pk=pk).first()
    if not report:
        raise Http404
    if not is_admin(request.user) and report.generated_by_id != request.user.id:
        raise Http404
    return JsonResponse(report.payload, safe=False, json_dumps_params={"indent": 2})
