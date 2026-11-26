from pathlib import Path

from django.core.management.base import BaseCommand, CommandError

from vocab import importer


class Command(BaseCommand):
    help = "Preview (and optionally apply) a UTF-8 vocabulary CSV/TSV using its header names."

    def add_arguments(self, parser):
        parser.add_argument("path")
        parser.add_argument("--level", default="", help="Default level for rows without one (e.g. N3).")
        parser.add_argument("--apply", action="store_true", help="Write changes. Without it, only preview.")
        parser.add_argument("--no-updates", action="store_true", help="Only create new entries.")

    def handle(self, *args, **opts):
        path = Path(opts["path"])
        if not path.is_file():
            raise CommandError(f"File not found: {path}")
        try:
            importer.check_extension(path.name)
            text = importer.decode_upload(path.read_bytes())
        except importer.ImportFileError as exc:
            raise CommandError(str(exc)) from None
        level = importer.parse_level(opts["level"]) if opts["level"] else ""
        delimiter = importer.detect_delimiter(path.name, text)
        rows = importer.parse_rows(text, delimiter)
        mapping = importer.guess_mapping(rows[0][1] if rows else [])
        preview = importer.build_preview(text, delimiter, mapping, True, level or "")
        for r in preview.rows:
            for msg in r.errors:
                self.stdout.write(self.style.ERROR(f"line {r.line}: {msg}"))
            for msg in r.warnings:
                self.stdout.write(self.style.WARNING(f"line {r.line}: {msg}"))
        self.stdout.write(f"Preview: {preview.counts}")
        if opts["apply"]:
            counts = importer.apply_preview(preview, include_updates=not opts["no_updates"],
                                            source_note=f"Imported from {path.name}")
            self.stdout.write(self.style.SUCCESS(f"Applied: {counts}"))
        else:
            self.stdout.write("Nothing written. Re-run with --apply to import.")
