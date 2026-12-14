"""Load the sample job descriptions. They are fictional, not real vacancies."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from resume_analyzer.models import Job, Skill
from resume_analyzer.services import analyze_job


class Command(BaseCommand):
    help = "Loads or refreshes the sample job descriptions. Safe to run more than once."

    def handle(self, *args, **options):
        if not Skill.objects.exists():
            raise CommandError("The skill list is empty. Run 'python manage.py load_skills' first.")

        path = settings.BASE_DIR / "analyzer" / "data" / "sample_jobs.json"
        try:
            entries = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise CommandError(f"Sample jobs file not found: {path}")
        except json.JSONDecodeError as exc:
            raise CommandError(f"sample_jobs.json is not valid JSON: {exc}")

        created = refreshed = 0
        for entry in entries:
            description = "\n".join(entry["lines"])
            job = Job.objects.filter(
                is_sample=True, title=entry["title"], company=entry["company"]
            ).first()
            if job is None:
                job = Job.objects.create(
                    owner=None,  # shared sample jobs never belong to one user
                    is_sample=True,
                    title=entry["title"],
                    company=entry["company"],
                    location=entry["location"],
                    description=description,
                )
                created += 1
            else:
                job.location = entry["location"]
                job.description = description
                job.save(update_fields=["location", "description", "updated_at"])
                refreshed += 1
            analyze_job(job)  # extract required and preferred skills

        self.stdout.write(
            self.style.SUCCESS(f"Sample jobs loaded: {created} created, {refreshed} refreshed.")
        )