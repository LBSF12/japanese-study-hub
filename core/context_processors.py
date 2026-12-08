from .levels import STUDY_LEVEL_CODES, current_level


def study_hub(request):
    match = getattr(request, "resolver_match", None)
    return {
        "current_url_name": f"{match.namespace}:{match.url_name}" if match and match.namespace
        else (match.url_name if match else ""),
        "study_level": current_level(),
        "study_levels": STUDY_LEVEL_CODES,
    }
