from django.core.management.base import BaseCommand

from study.syllabus import import_lists, source_dir


class Command(BaseCommand):
    help = ("Read the supplied grammar lists (read-only) and build/refresh the syllabus: N3 (xlsx sheet N3 + "
            "passjapanesetest PDF) and N2 (xlsx sheet N2). Safe to re-run.")

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=None, help="Folder containing the files (default: exams/<level>).")
        parser.add_argument("--level", choices=["N3", "N2"], default=None,
                            help="Only this level (default: every level whose exams folder exists).")

    def handle(self, *args, **opts):
        levels = [opts["level"]] if opts["level"] else [lv for lv in ("N3", "N2") if source_dir(lv).is_dir()]
        for level in levels:
            r = import_lists(opts["dir"], level=level)
            for f in r["missing_files"]:
                self.stdout.write(self.style.WARNING(f"Missing: {f}"))
            for u in r["pdf_unverified"]:
                self.stdout.write(self.style.WARNING(f"Not found on its page, skipped: {u}"))
            self.stdout.write(self.style.SUCCESS(
                f"{level} | xlsx rows: {r['xlsx_rows']} | pdf rows: {r['pdf_rows']} | distinct listed points: "
                f"{r['listed_points']} (grammar points {r['points_before']} -> {r['points_after']})"))
