from django.core.management.base import BaseCommand

from mock import loader


class Command(BaseCommand):
    help = "Load (or reload) the mock-exam JSON files in private_data/exams into the database. Attempts are kept."

    def add_arguments(self, parser):
        parser.add_argument("--level", choices=["N1", "N2", "N3", "N4", "N5"])

    def handle(self, *args, **o):
        loaded, failed = loader.load_all(o["level"])
        for exam in loaded:
            self.stdout.write(f"{exam.slug}: {exam.total_questions} questions"
                              + (f" ({len(exam.warnings)} warnings)" if exam.warnings else ""))
        for name, err in failed:
            self.stderr.write(f"{name}: {err}")
        self.stdout.write(f"{len(loaded)} loaded, {len(failed)} failed.")
