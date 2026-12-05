"""Load the starter skills from analyzer/data/skills.json into the database."""
import json

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from resume_analyzer.models import Skill


class Command(BaseCommand):
    help = "Loads or updates the master skill list. Safe to run more than once."

    def handle(self, *args, **options):
        path = settings.BASE_DIR / "analyzer" / "data" / "skills.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise CommandError(f"Skills file not found: {path}")
        except json.JSONDecodeError as exc:
            raise CommandError(f"skills.json is not valid JSON: {exc}")

        created = updated = 0
        for category, skills in data.items():
            for name, aliases in skills.items():
                skill = Skill.objects.filter(name__iexact=name).first()
                if skill is None:
                    Skill.objects.create(name=name, category=category, aliases=aliases)
                    created += 1
                elif skill.category != category or skill.aliases != aliases:
                    skill.category, skill.aliases = category, aliases
                    skill.save(update_fields=["category", "aliases"])
                    updated += 1

        self.stdout.write(self.style.SUCCESS(f"Skills loaded: {created} created, {updated} updated."))