from django.db import transaction

from .models import Notification


def create_notification(recipient, title, body="", url="", kind="system", email=True):
    notification = Notification.objects.create(recipient=recipient, title=title, body=body, url=url, kind=kind)
    if email:
        transaction.on_commit(lambda: _queue_email(notification.pk, recipient.email))
    return notification


def _queue_email(notification_id, recipient_email):
    from apps.core.tasks import send_notification_email

    try:
        send_notification_email.delay(notification_id, recipient_email)
    except Exception:
        send_notification_email(notification_id, recipient_email)
