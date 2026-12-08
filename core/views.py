from django.contrib import messages
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST

from .levels import STUDY_LEVEL_CODES
from .models import LearnerPreference


@require_POST
def set_level(request):
    """Switch the level studied everywhere (Today, Grammar, Words, Reading, Mistakes). Progress is kept per item."""
    level = request.POST.get("level", "")
    if level in STUDY_LEVEL_CODES:
        pref = LearnerPreference.load()
        if pref.current_level != level:
            pref.current_level = level
            pref.save(update_fields=["current_level"])
            messages.success(request, f"Now studying {level}.")
    nxt = request.POST.get("next", "")
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}) or not nxt.startswith("/"):
        nxt = "/"
    # Detail pages and running sessions belong to one level: go to the matching list instead.
    for prefix, target in (("/session/", "/"), ("/grammar/", "/grammar/"), ("/reading/", "/reading/"),
                           ("/vocab/", "/vocab/")):
        if nxt.startswith(prefix) and nxt != target:
            nxt = target
            break
    return redirect(nxt)
