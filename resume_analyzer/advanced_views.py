"""Views for the bullet improver, the interview questions and the career roadmap."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from .forms import InterviewJobForm, RoadmapForm
from .models import Resume
from .services import bullet_improvements_for, interview_questions_for, roadmap_for


@login_required
def resume_improve(request, pk):
    # user=request.user: other people's resumes return 404.
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    if resume.extraction_status != Resume.ExtractionStatus.SUCCESS:
        messages.warning(request, "This resume has no readable text to review.")
        return redirect("resume_detail", pk=resume.pk)
    result = bullet_improvements_for(resume)
    return render(
        request,
        "resume_analyzer/resume_improve.html",
        {"resume": resume, "bullets": result["bullets"], "summary": result["summary"]},
    )


@login_required
def resume_interview(request, pk):
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    if resume.extraction_status != Resume.ExtractionStatus.SUCCESS:
        messages.warning(request, "This resume has no readable text to build questions from.")
        return redirect("resume_detail", pk=resume.pk)

    form = InterviewJobForm(request.user, request.GET)
    job = form.cleaned_data.get("job") if form.is_valid() else None
    return render(
        request,
        "resume_analyzer/resume_interview.html",
        {
            "resume": resume,
            "job": job,
            "form": form,
            "questions": interview_questions_for(resume, job),
        },
    )


@login_required
def roadmap(request):
    resumes = Resume.objects.filter(
        user=request.user, extraction_status=Resume.ExtractionStatus.SUCCESS
    ).order_by("-uploaded_at")
    latest = resumes.first()
    if latest is None:
        return render(request, "resume_analyzer/roadmap.html", {"no_resume": True})

    data = request.GET.copy()
    data.setdefault("resume", str(latest.pk))
    form = RoadmapForm(request.user, data)

    result, selected = None, None
    if form.is_valid():
        selected = form.cleaned_data["resume"]
        result = roadmap_for(selected, form.cleaned_data["q"])
    return render(
        request,
        "resume_analyzer/roadmap.html",
        {"form": form, "roadmap": result, "selected_resume": selected},
    )