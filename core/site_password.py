"""One shared password in front of the whole site (for when it is reachable from the internet).

Turned on by setting JSH_SITE_PASSWORD. Every request without the password goes to /login/ — pages, audio, AI calls,
the admin, everything — except /login/, /healthz (for Docker's health check) and the CSS/JS files.

Security notes:
- The password is compared in constant time (hmac.compare_digest), so timing can't reveal it letter by letter.
- After MAX_TRIES wrong passwords from one address, that address is locked out for LOCK_MINUTES (stops guessing).
- On success the session id is replaced (stops "session fixation"), and the session remembers a fingerprint of
  the password: change the password and every device is signed out.
"""
import hashlib
import hmac
import logging
from urllib.parse import quote

from django.conf import settings
from django.core.cache import cache
from django.http import HttpResponse, JsonResponse
from django.shortcuts import redirect, render
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_http_methods

log = logging.getLogger("jsh.security")
SESSION_KEY = "site_pass"
OPEN_PATHS = ("/login/", "/healthz", "/static/", "/favicon.ico")
MAX_TRIES = 5
LOCK_MINUTES = 15
REMEMBER_DAYS = 30


def _fingerprint():
    return hmac.new(settings.SECRET_KEY.encode(), settings.JSH_SITE_PASSWORD.encode(), hashlib.sha256).hexdigest()[:32]


def client_ip(request):
    # Behind the Cloudflare tunnel every request arrives from cloudflared; the visitor's address is in this header.
    # Only trust it when we know a proxy is in front (otherwise anyone could fake it).
    if settings.JSH_BEHIND_PROXY and request.headers.get("CF-Connecting-IP"):
        return request.headers["CF-Connecting-IP"]
    return request.META.get("REMOTE_ADDR", "")


def is_unlocked(request):
    return not settings.JSH_SITE_PASSWORD or request.session.get(SESSION_KEY) == _fingerprint()


class SitePasswordMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if is_unlocked(request) or request.path.startswith(OPEN_PATHS):
            return self.get_response(request)
        wants_page = request.method == "GET" and "text/html" in request.headers.get("Accept", "text/html")
        if wants_page:
            return redirect(f"/login/?next={quote(request.get_full_path())}")
        return JsonResponse({"error": "Signed out. Reload the page and enter the password."}, status=401)


@require_http_methods(["GET", "POST"])
def login(request):
    nxt = request.POST.get("next") or request.GET.get("next") or "/"
    if not url_has_allowed_host_and_scheme(nxt, allowed_hosts={request.get_host()}, require_https=request.is_secure()):
        nxt = "/"  # never bounce to another website after signing in ("open redirect")
    if is_unlocked(request):
        return redirect(nxt)
    ip, error = client_ip(request), ""
    key = f"site-pass-fails:{ip}"
    fails = cache.get(key, 0)
    if request.method == "POST":
        if fails >= MAX_TRIES:
            error = f"Too many wrong passwords. Try again in {LOCK_MINUTES} minutes."
        elif hmac.compare_digest(request.POST.get("password", "").encode(), settings.JSH_SITE_PASSWORD.encode()):
            cache.delete(key)
            request.session.cycle_key()
            request.session[SESSION_KEY] = _fingerprint()
            request.session.set_expiry(REMEMBER_DAYS * 86400 if request.POST.get("remember") else 0)
            log.info("site password accepted from %s", ip)
            return redirect(nxt)
        else:
            cache.set(key, fails + 1, LOCK_MINUTES * 60)
            log.warning("wrong site password from %s (%d/%d)", ip, fails + 1, MAX_TRIES)
            left = MAX_TRIES - fails - 1
            error = "Wrong password." + (f" {left} tries left." if left else f" Locked for {LOCK_MINUTES} minutes.")
    resp = render(request, "core/login.html", {"next": nxt, "error": error}, status=401 if error else 200)
    resp["Cache-Control"] = "no-store"
    return resp


@require_http_methods(["POST"])
def logout(request):
    request.session.flush()
    return redirect("/login/")


def healthz(request):
    """Docker asks this every 30 s to see if the app is alive. Says nothing about the app."""
    return HttpResponse("ok", content_type="text/plain")
