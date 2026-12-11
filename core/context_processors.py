from django.conf import settings

from ai import config as ai_config

from .levels import STUDY_LEVEL_CODES, current_level


def study_hub(request):
    match = getattr(request, "resolver_match", None)
    return {
        "current_url_name": f"{match.namespace}:{match.url_name}" if match and match.namespace
        else (match.url_name if match else ""),
        "study_level": current_level(),
        "study_levels": STUDY_LEVEL_CODES,
        "all_levels": ["N5", "N4", "N3", "N2", "N1"],
        "ai_ready": ai_config.is_configured(),
        "site_password_on": bool(settings.JSH_SITE_PASSWORD),
    }
