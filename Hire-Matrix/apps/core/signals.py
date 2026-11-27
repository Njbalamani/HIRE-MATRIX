from django.apps import apps
from django.conf import settings
from django.contrib.auth.signals import user_logged_in
from django.db.models.signals import post_save
from django.dispatch import receiver

from .audit import record_audit


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def ensure_role_profile(sender, instance, created, **kwargs):
    if not created:
        return
    candidate_model = apps.get_model("accounts", "CandidateProfile")
    recruiter_model = apps.get_model("accounts", "RecruiterProfile")
    if instance.role == instance.ROLE_CANDIDATE:
        candidate_model.objects.get_or_create(user=instance)
    elif instance.role == instance.ROLE_RECRUITER:
        recruiter_model.objects.get_or_create(user=instance)


@receiver(user_logged_in)
def audit_login(sender, request, user, **kwargs):
    if request:
        record_audit(request, "user.login", user, {"username": user.username})
