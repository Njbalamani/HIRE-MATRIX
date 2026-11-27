from django.conf import settings


def hirematrix_context(request):
    user = getattr(request, "user", None)
    unread_count = 0
    if user and user.is_authenticated:
        unread_count = user.notifications.filter(is_read=False).count()
    return {
        "platform_name": "HireMatrix",
        "platform_tagline": "Intelligent recruitment, human decisions.",
        "unread_notifications": unread_count,
        "ai_disclaimer": settings.AI_MODEL_VERSION,
    }
