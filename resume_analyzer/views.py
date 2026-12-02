from django.http import HttpResponse


def home(request):
    """Temporary view to confirm the project is wired up correctly."""
    return HttpResponse(
        "<h1>AI Resume Analyzer & Job Matcher</h1>"
        "<p>Phase 1 setup is working. Django and PostgreSQL are connected.</p>"
    )