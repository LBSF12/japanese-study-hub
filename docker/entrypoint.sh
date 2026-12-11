#!/bin/sh
# Runs every time the container starts.
set -e  # stop at the first error, so a failed migration never starts a half-updated app

# Back up the database before changing it (only if one exists yet).
if [ -f /app/private_data/db.sqlite3 ]; then
    python manage.py backup_db
fi

# Bring the database tables up to date with the code in this image.
python manage.py migrate --noinput

# Start the production web server.
#  --workers 1 --threads 8 : one process (the import queue and login lockout live in its memory), 8 requests at once
#  --timeout 180           : AI answers and big audio files can take a while
exec gunicorn config.wsgi:application \
    --bind 0.0.0.0:8000 \
    --workers 1 --threads 8 \
    --timeout 180 \
    --access-logfile - \
    --forwarded-allow-ips "*"
