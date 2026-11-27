from django import template

register = template.Library()


@register.filter
def status_badge(value):
    return str(value or "unknown").replace("_", " ").title()


@register.filter
def percent(value):
    try:
        return f"{float(value):.1f}"
    except (TypeError, ValueError):
        return "0.0"


@register.filter
def initials(value):
    parts = str(value or "").split()
    if not parts:
        return "HM"
    return "".join(part[0] for part in parts[:2]).upper()


@register.filter
def short_date(value):
    return value.strftime("%d %b %Y") if value else "—"
