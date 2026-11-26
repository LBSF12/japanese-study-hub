from django.core.management.base import BaseCommand

from study.syllabus import import_lists


class Command(BaseCommand):
    help = "Read the two supplied N3 grammar lists (read-only) and build/refresh the syllabus. Safe to re-run."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=None, help="Folder containing the two files (default: exams/N3).")

    def handle(self, *args, **opts):
        r = import_lists(opts["dir"])
        for f in r["missing_files"]:
            self.stdout.write(self.style.WARNING(f"Missing: {f}"))
        for u in r["pdf_unverified"]:
            self.stdout.write(self.style.WARNING(f"Not found on its page, skipped: {u}"))
        self.stdout.write(self.style.SUCCESS(
            f"xlsx rows: {r['xlsx_rows']} · pdf rows: {r['pdf_rows']} · distinct listed points: {r['listed_points']} "
            f"(grammar points {r['points_before']} → {r['points_after']})"))
