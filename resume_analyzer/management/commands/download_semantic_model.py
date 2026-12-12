"""Download the semantic matching model once, so the first match is not slow."""
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from analyzer import semantic_matcher


class Command(BaseCommand):
    help = "Downloads and loads the semantic matching model (about 90 MB the first time)."

    def handle(self, *args, **options):
        name = getattr(settings, "SEMANTIC_MODEL_NAME", semantic_matcher.DEFAULT_MODEL)
        self.stdout.write(f"Loading {name} ...")
        try:
            semantic_matcher.load_model(name)
        except semantic_matcher.SemanticUnavailable as exc:
            raise CommandError(str(exc))
        self.stdout.write(self.style.SUCCESS("Model ready."))