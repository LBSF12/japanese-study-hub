import sys

from django.core.management.base import BaseCommand, CommandError

from ai import config
from ai.gemini import AIError
from mock import extract, loader


class Command(BaseCommand):
    help = ("Read your past papers (PDF + MP3 under EXAMS_DIR) with Gemini and turn them into mock exams. "
            "Resumable: finished papers are skipped and each Gemini answer is cached.")

    def add_arguments(self, parser):
        parser.add_argument("--level", choices=["N1", "N2", "N3", "N4", "N5"])
        parser.add_argument("--only", help="One exam, e.g. n2-2023-12")
        parser.add_argument("--limit", type=int, default=0, help="Stop after this many papers")
        parser.add_argument("--force", action="store_true", help="Ask Gemini again even if cached / done")
        parser.add_argument("--list", action="store_true", help="Only list the papers found")
        parser.add_argument("--timing", action="store_true",
                            help="Only add per-question listening times to papers already imported")

    def handle(self, *args, **o):
        for stream in (sys.stdout, sys.stderr):  # Windows consoles (cp932) cannot print Chinese file names
            if hasattr(stream, "reconfigure"):
                stream.reconfigure(errors="replace")
        papers = extract.discover(o["level"])
        if o["only"]:
            papers = [p for p in papers if p.slug == o["only"]]
        if o["list"]:
            for p in papers:
                state = "done" if p.json_path.is_file() else "to do"
                self.stdout.write(f"{p.slug:12} {state:6} audio={'yes' if p.audio else 'no '} "
                                  f"key={len(p.answers)} script={len(p.scripts)}  {p.folder}")
            self.stdout.write(f"{len(papers)} papers")
            return
        if not config.is_configured():
            raise CommandError("No Gemini API key. Add it in the app under Settings → AI assistant.")
        if o["timing"]:
            return self.timing(papers, o["force"])
        import time

        done = tried = 0
        for p in papers:
            if p.json_path.is_file() and not o["force"]:
                continue
            self.stdout.write(f"{p.slug}: {p.paper.name}")
            try:
                path = extract.Importer(p, log=self.stdout.write, force=o["force"]).run()
                exam, warnings = loader.load_file(path)
            except AIError as e:
                self.stderr.write(f"  stopped: {e}")
                if "quota" in str(e):
                    self.stderr.write("  The free daily quota is probably used up; run the command again later.")
                    break
                continue
            except ValueError as e:
                self.stderr.write(f"  extracted, but the file did not pass checks: {e}")
                continue
            self.stdout.write(self.style.SUCCESS(
                f"  loaded: {exam.total_questions} questions" + (f", {len(warnings)} warnings" if warnings else "")))
            done += 1
            if o["limit"] and done >= o["limit"]:
                break
        self.stdout.write(f"{done} papers imported.")

    def timing(self, papers, force):
        import json

        import time

        done = tried = 0
        for p in papers:
            if not p.json_path.is_file() or not p.audio:
                continue
            data = json.loads(p.json_path.read_text(encoding="utf-8"))
            lst = extract._listening(data)
            if not lst or (not force and all(q.get("audio_start") is not None
                                             for m in lst["mondai"] for q in m["questions"])):
                continue
            if done or tried:
                time.sleep(65)  # each recording is ~56k tokens: stay under the free per-minute limit
            tried += 1
            self.stdout.write(f"{p.slug}: listening times")
            self.stdout.flush()
            for attempt in range(2):
                try:
                    extract.add_timing(p, log=self.stdout.write, force=force)
                    loader.load_file(p.json_path)
                    done += 1
                    break
                except AIError as e:
                    self.stderr.write(f"  stopped: {str(e)[:120]}")
                    if getattr(e, "daily", False):
                        self.stdout.write(f"{done} papers timed. Today's free requests are used up; run again tomorrow.")
                        return
                    if attempt == 0:
                        time.sleep(70)
        self.stdout.write(f"{done} papers timed.")
