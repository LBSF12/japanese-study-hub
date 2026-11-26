def study_hub(request):
    match = getattr(request, "resolver_match", None)
    return {
        "current_url_name": f"{match.namespace}:{match.url_name}" if match and match.namespace
        else (match.url_name if match else ""),
    }
