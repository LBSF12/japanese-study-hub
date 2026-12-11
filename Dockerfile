# Japanese Study Hub — container image
#
# Build:  docker build -t japanese-study-hub .
# Run:    docker compose up -d        (see compose.yaml — it adds your data folders and settings)
#
# The image holds only the app's code. Your database, API key, exam PDFs/MP3s and passwords are NOT inside it:
# they are attached when the container starts (volumes + env file), so the image is safe to store on GitHub.

# 1) Start from a small official Python image (Debian Linux + Python 3.13).
FROM python:3.13-slim

# 2) Python settings for containers: no .pyc files, print logs straight away (so `docker logs` shows them).
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    JSH_DEBUG=false \
    JSH_STATIC_ROOT=/app/staticfiles

WORKDIR /app

# 3) Install the Python packages first. Docker caches each step: as long as the requirements files don't change,
#    rebuilding after a code change skips this slow step.
COPY requirements.txt requirements-docker.txt ./
RUN pip install -r requirements-docker.txt

# 4) Copy the app's code (.dockerignore keeps out .venv, private_data, exams, .git …).
COPY . .

# 5) Gather CSS/JS into /app/staticfiles. A throwaway key is used here so no real secret ends up in the image.
RUN JSH_SECRET_KEY=build-only-not-secret JSH_DATA_DIR=/tmp/build-data python manage.py collectstatic --noinput \
    && rm -rf /tmp/build-data

# 6) Don't run as root: if someone ever broke into the app, they would not be root in the container.
RUN useradd --create-home --uid 1000 app \
    && mkdir -p /app/private_data /app/exams \
    && chown -R app:app /app/private_data /app/exams \
    && chmod +x /app/docker/entrypoint.sh
USER app

# 7) The app listens on port 8000 inside the container.
EXPOSE 8000

# 8) Docker checks every 30 s that the app answers; `docker ps` then shows "healthy".
HEALTHCHECK --interval=30s --timeout=5s --start-period=40s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

# 9) On start: back up + migrate the database, then run the production web server (see docker/entrypoint.sh).
ENTRYPOINT ["/app/docker/entrypoint.sh"]
