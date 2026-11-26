import sqlite3
from datetime import datetime

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Write a consistent copy of the SQLite database to the backups folder (safe while running)."

    def handle(self, *args, **opts):
        settings.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        target = settings.BACKUP_DIR / f"db-{datetime.now():%Y%m%d-%H%M%S}.sqlite3"
        source = sqlite3.connect(settings.DATABASES["default"]["NAME"])
        dest = sqlite3.connect(target)
        with dest:
            source.backup(dest)
        dest.close()
        source.close()
        self.stdout.write(self.style.SUCCESS(f"Backup written to {target}"))
