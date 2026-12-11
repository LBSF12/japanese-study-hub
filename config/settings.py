"""Settings for Japanese Study Hub (personal, local-first Django app).

Configuration comes from environment variables or an optional `.env` file in
the project root (see `.env.example`). Private data (database, uploads,
secret key, backups) lives in JSH_DATA_DIR, which is outside `static/` and is
excluded from Git.
"""

import os
import secrets
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=VALUE lines; existing env vars win."""
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


_load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DATA_DIR = Path(os.environ.get("JSH_DATA_DIR", BASE_DIR / "private_data")).resolve()
DATA_DIR.mkdir(parents=True, exist_ok=True)


def _secret_key() -> str:
    key = os.environ.get("JSH_SECRET_KEY")
    if key:
        return key
    key_file = DATA_DIR / "secret_key.txt"
    if not key_file.exists():
        key_file.write_text(secrets.token_urlsafe(50), encoding="utf-8")
    return key_file.read_text(encoding="utf-8").strip()


SECRET_KEY = _secret_key()
DEBUG = _env_bool("JSH_DEBUG", True)

def _env_list(name: str) -> list:
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


# Host names the app answers to. Add your tunnel's name, e.g. JSH_ALLOWED_HOSTS=study.example.com
ALLOWED_HOSTS = ["127.0.0.1", "localhost", "[::1]"] + _env_list("JSH_ALLOWED_HOSTS")
# Forms posted from these https:// addresses are accepted (CSRF), e.g. https://study.example.com
CSRF_TRUSTED_ORIGINS = _env_list("JSH_CSRF_TRUSTED_ORIGINS")

# --- Online use --------------------------------------------------------------------------------------
# A shared password in front of every page (core/site_password.py). Empty = no password (local use).
JSH_SITE_PASSWORD = os.environ.get("JSH_SITE_PASSWORD", "")
# True when a proxy such as the Cloudflare tunnel sits in front: trust its https / visitor-address headers.
JSH_BEHIND_PROXY = _env_bool("JSH_BEHIND_PROXY", False)
if JSH_BEHIND_PROXY:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
# Send the sign-in cookie over https only (turn on when you only use the https tunnel address).
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = _env_bool("JSH_SECURE_COOKIES", False)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "core",
    "vocab",
    "practice",
    "study",
    "ai",
    "mock",
    "talk",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",  # serves CSS/JS when DEBUG is off (in Docker)
    "django.contrib.sessions.middleware.SessionMiddleware",
    "core.site_password.SitePasswordMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "core.context_processors.study_hub",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": DATA_DIR / "db.sqlite3",
    }
}

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = os.environ.get("JSH_TIME_ZONE", "Asia/Tokyo")
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
# Where `collectstatic` gathers CSS/JS for production. In Docker this is inside the image (/app/staticfiles).
STATIC_ROOT = Path(os.environ.get("JSH_STATIC_ROOT", DATA_DIR / "staticfiles"))

# Private uploads (never served from static/). Not exposed through a URL.
MEDIA_ROOT = DATA_DIR / "media"
BACKUP_DIR = DATA_DIR / "backups"

# Past papers you own (PDF + MP3). Read in place, never copied, to save disk space.
EXAMS_DIR = Path(os.environ.get("JSH_EXAMS_DIR", BASE_DIR / "exams")).resolve()
# Extracted mock exams (one JSON per paper). Private: never committed.
MOCK_DIR = DATA_DIR / "exams"
# Tests and offline demos: answer AI calls with canned text instead of calling Google.
JSH_AI_FAKE = _env_bool("JSH_AI_FAKE", False)

# Folders the app may read audio from. Files are referenced in place (never
# copied or modified) and are only served through a view that checks the
# resolved path stays inside one of these roots. Uploaded MP3s go to "uploads".
JSH_SOURCE_DIR = Path(os.environ.get("JSH_SOURCE_DIR", BASE_DIR)).resolve()
JSH_AUDIO_ROOTS = {
    "exams": JSH_SOURCE_DIR / "exams",
    "source_materials": JSH_SOURCE_DIR / "source_materials",
    "uploads": MEDIA_ROOT / "audio",
}
JSH_MAX_AUDIO_UPLOAD_BYTES = int(float(os.environ.get("JSH_MAX_AUDIO_UPLOAD_MB", "300")) * 1024 * 1024)

# Upload limits. Import files are parsed in memory and stored as text in the
# database, so they are never written to a user-controlled path.
JSH_MAX_UPLOAD_BYTES = int(float(os.environ.get("JSH_MAX_UPLOAD_MB", "5")) * 1024 * 1024)
DATA_UPLOAD_MAX_MEMORY_SIZE = 10 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = JSH_MAX_UPLOAD_BYTES + 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

SESSION_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Lax"
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"

LOGGING = {  # print to the console, so `docker logs` shows it
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"jsh.security": {"handlers": ["console"], "level": "INFO"}},
}
