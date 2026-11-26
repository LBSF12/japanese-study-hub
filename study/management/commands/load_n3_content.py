from django.core.management.base import BaseCommand

from study.loader import load_all


class Command(BaseCommand):
    help = "Load prepared N3 content (grammar, words, reading). Safe to re-run: no duplicates, progress untouched."

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=None, help="Folder with grammar.json / vocab.json / reading.json.")

    def handle(self, *args, **opts):
        r = load_all(opts["dir"])
        for w in r["warnings"]:
            self.stdout.write(self.style.WARNING(f"warning: {w}"))
        for d in r["drafts"]:
            self.stdout.write(self.style.ERROR(f"kept as draft: {d}"))
        self.stdout.write(self.style.SUCCESS(
            f"grammar points: {r['points']} | passages: {r['passages']} | words: {r['words_created']} new, "
            f"{r['words_updated']} updated | questions: {r['exercises_created']} new, {r['exercises_updated']} updated | "
            f"drafts: {len(r['drafts'])}"))
