from django.core.management.base import BaseCommand

from study.loader import load_all


class Command(BaseCommand):
    help = ("Load prepared content for N3 (study/content) and N2 (study/content/n2): grammar, words, reading. "
            "Safe to re-run: no duplicates, progress untouched.")

    def add_arguments(self, parser):
        parser.add_argument("--dir", default=None, help="Load only this folder, as N3 content (used by tests).")
        parser.add_argument("--level", choices=["N3", "N2"], default=None, help="Load only this level.")

    def handle(self, *args, **opts):
        levels = (opts["level"],) if opts["level"] else ("N3", "N2")
        r = load_all(opts["dir"], levels=levels)
        for w in r["warnings"]:
            self.stdout.write(self.style.WARNING(f"warning: {w}"))
        for d in r["drafts"]:
            self.stdout.write(self.style.ERROR(f"kept as draft: {d}"))
        self.stdout.write(self.style.SUCCESS(
            f"levels: {', '.join(levels)} | grammar points: {r['points']} | passages: {r['passages']} | "
            f"words: {r['words_created']} new, {r['words_updated']} updated, {r['words_other_level']} already at "
            f"another level (tagged only) | questions: {r['exercises_created']} new, {r['exercises_updated']} updated | "
            f"drafts: {len(r['drafts'])}"))
