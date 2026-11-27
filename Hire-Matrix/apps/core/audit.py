import threading

from .models import AuditLog

_local = threading.local()


def set_current_ip(ip_address):
    _local.ip_address = ip_address


def get_current_ip():
    return getattr(_local, "ip_address", None)


def client_ip_from_request(request):
    return request.META.get("REMOTE_ADDR") or None


def record_audit(request, action, instance=None, detail=None):
    actor = request.user if getattr(request, "user", None) and request.user.is_authenticated else None
    model_name = instance.__class__.__name__ if instance is not None else ""
    object_id = str(instance.pk) if instance is not None and instance.pk else ""
    return AuditLog.objects.create(
        actor=actor,
        action=action,
        model_name=model_name,
        object_id=object_id,
        detail=detail or {},
        ip_address=client_ip_from_request(request) or get_current_ip(),
    )


class AuditLoggingMixin:
    def _audit_action(self, request):
        return f"api.{getattr(self, 'action', 'request')}.{request.method.lower()}"

    def _get_audit_instance(self):
        audit_instance = getattr(self, "audit_instance", None)
        if audit_instance is not None:
            return audit_instance
        if hasattr(self, "get_object"):
            try:
                return self.get_object()
            except Exception:
                return None
        return None

    def finalize_response(self, request, response, *args, **kwargs):
        if (
            request.method not in ("GET", "HEAD", "OPTIONS")
            and 200 <= response.status_code < 300
            and getattr(request.user, "is_authenticated", False)
        ):
            record_audit(
                request,
                self._audit_action(request),
                self._get_audit_instance(),
                {"path": request.path},
            )
        return super().finalize_response(request, response, *args, **kwargs)
