from django import template

register = template.Library()


@register.filter
def short_duration(delta):
    """timedelta -> '4m 10s' / '1h 5m'."""
    if not delta:
        return ""
    seconds = int(delta.total_seconds())
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    if hours:
        return f"{hours}h {minutes}m"
    if minutes:
        return f"{minutes}m {secs}s"
    return f"{secs}s"


@register.filter
def get_item(mapping, key):
    return mapping.get(key) if mapping else None


@register.filter
def seconds_clock(seconds):
    """3725 -> '1:02:05', 125 -> '2:05'."""
    try:
        seconds = max(0, int(seconds))
    except (TypeError, ValueError):
        return ""
    hours, rem = divmod(seconds, 3600)
    minutes, secs = divmod(rem, 60)
    return f"{hours}:{minutes:02d}:{secs:02d}" if hours else f"{minutes}:{secs:02d}"
