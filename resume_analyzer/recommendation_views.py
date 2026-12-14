"""The recommendations page."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .forms import RecommendationForm
from .models import Resume
from .services import recommend_jobs, visible_jobs


@login_required
def recommendations(request):
    resumes = Resume.objects.filter(
        user=request.user, extraction_status=Resume.ExtractionStatus.SUCCESS
    ).order_by("-uploaded_at")
    latest = resumes.first()
    if latest is None:
        return render(request, "resume_analyzer/recommendations.html", {"no_resume": True})

    # Opening the page with no filters ranks jobs for the newest resume.
    data = request.GET.copy()
    data.setdefault("resume", str(latest.pk))
    data.setdefault("sort", "coverage")
    form = RecommendationForm(request.user, data)

    rows, selected = [], None
    if form.is_valid():
        selected = form.cleaned_data["resume"]
        rows = recommend_jobs(
            selected,
            query=form.cleaned_data["q"],
            skills=form.cleaned_data["skills"],
            sort=form.cleaned_data["sort"] or "coverage",
        )
    return render(
        request,
        "resume_analyzer/recommendations.html",
        {
            "form": form,
            "rows": rows,
            "selected_resume": selected,
            "total_jobs": visible_jobs(request.user).count(),
        },
    )