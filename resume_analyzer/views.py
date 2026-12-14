"""Web-layer views: they handle requests and responses, not NLP logic."""
import os

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import ProfileForm, RegisterForm, ResumeUploadForm
from .models import JobMatch, Resume, ResumeAnalysis
from .services import process_resume , recommend_jobs
from .validators import clean_original_filename

MAX_RESUMES_PER_USER = getattr(settings, "MAX_RESUMES_PER_USER", 10)

# Chart colours: green = full points, amber = partial, red = none.
STATUS_COLORS = {"full": "#16a34a", "partial": "#f59e0b", "missing": "#ef4444"}


def home(request):
    """Send visitors to the right place depending on login status."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    return redirect("login")


def register(request):
    """Create a new account and log the user in immediately."""
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome! Your account has been created.")
            return redirect("dashboard")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form})


def _chart_data(analysis):
    """Shape the score breakdown for the Chart.js bar chart."""
    components = (analysis.score_breakdown or {}).get("components", [])
    return {
        "labels": [c["label"] for c in components],
        "earned": [c["earned"] for c in components],
        "possible": [c["possible"] for c in components],
        "percent": [round(c["earned"] / c["possible"] * 100) for c in components],
        "colors": [STATUS_COLORS.get(c["status"], "#94a3b8") for c in components],
    }


@login_required
def dashboard(request):
    """Summary of the user's own resume analyses."""
    analyses = (
        ResumeAnalysis.objects.filter(resume__user=request.user)
        .select_related("resume")
        .order_by("-analyzed_at")
    )
    recent = list(analyses[:5])
    latest = recent[0] if recent else None
    latest_match = (
        JobMatch.objects.filter(resume__user=request.user)
        .select_related("job")
        .order_by("-updated_at")
        .first()
    )
    top_jobs = recommend_jobs(latest.resume)[:3] if latest else []
    stats = [
        {
            "label": "Resume score",
            "icon": "bi-file-earmark-check",
            "value": f"{latest.completeness_score:.0f}/100" if latest else None,
            "hint": "Completeness, not an ATS score" if latest else "Available after your first analysis",
        },
        {
            "label": "Skills detected",
            "icon": "bi-lightning-charge",
            "value": str(latest.skills_count) if latest else None,
            "hint": "In your latest analyzed resume" if latest else "Extracted from your resume",
        },
        {
            "label": "Job match",
            "icon": "bi-bullseye",
            "value": f"{latest_match.text_similarity:.0f}%" if latest_match else None,
            "hint": (f"Text similarity with {latest_match.job.title}" if latest_match else "Run a match on the Job Matching page"),
        },
        {
            "label": "Skill coverage",
            "icon": "bi-pie-chart",
            "value": f"{latest_match.skill_coverage:.0f}%" if latest_match else None,
            "hint": (f"Required skills you already have" if latest_match else "Run a match on the Job Matching page"),
        },
    ]
    return render(
        request,
        "resume_analyzer/dashboard.html",
        {
            "stats": stats,
            "latest": latest,
            "recent": recent,
            "chart_data": _chart_data(latest) if latest else None,
            "top_jobs": top_jobs,
        },
    )


@login_required
def profile(request):
    """Show and update the logged-in user's own profile only."""
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        form = ProfileForm(instance=request.user)

    return render(request, "resume_analyzer/profile.html", {"form": form})


# ---------------------------------------------------------------------
# Resumes. Every query below filters by user=request.user, so one user
# can never see, download, re-analyze or delete another user's resume.
# ---------------------------------------------------------------------
@login_required
def resume_list(request):
    resumes = (
        Resume.objects.filter(user=request.user)
        .select_related("analysis")
        .annotate(skill_count=Count("resume_skills"))
    )
    return render(
        request,
        "resume_analyzer/resume_list.html",
        {"resumes": resumes, "max_resumes": MAX_RESUMES_PER_USER},
    )


@login_required
def resume_upload(request):
    if request.method == "POST":
        if Resume.objects.filter(user=request.user).count() >= MAX_RESUMES_PER_USER:
            messages.error(
                request,
                f"You can store up to {MAX_RESUMES_PER_USER} resumes. Delete one to upload another.",
            )
            return redirect("resume_list")

        form = ResumeUploadForm(request.POST, request.FILES)
        if form.is_valid():
            upload = form.cleaned_data["file"]
            resume = form.save(commit=False)
            resume.user = request.user  # must be set before saving: the file path uses it
            resume.original_filename = clean_original_filename(upload.name)
            resume.file_size = upload.size
            if not resume.title:
                resume.title = os.path.splitext(resume.original_filename)[0][:150]
            resume.save()

            result = process_resume(resume)
            if result.status == "success":
                messages.success(request, "Resume uploaded and analyzed.")
            elif result.status == "no_text":
                messages.warning(request, "Resume uploaded, but no text could be extracted.")
            else:
                messages.error(request, "Resume uploaded, but it could not be read.")
            return redirect("resume_detail", pk=resume.pk)
    else:
        form = ResumeUploadForm()

    return render(
        request,
        "resume_analyzer/resume_upload.html",
        {"form": form, "max_size_mb": settings.MAX_UPLOAD_SIZE_MB},
    )


@login_required
def resume_detail(request, pk):
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    resume_skills = resume.resume_skills.select_related("skill").order_by(
        "skill__category", "-mentions", "skill__name"
    )
    analysis = ResumeAnalysis.objects.filter(resume=resume).first()
    return render(
        request,
        "resume_analyzer/resume_detail.html",
        {
            "resume": resume,
            "resume_skills": resume_skills,
            "parsed": resume.parsed_data,
            "analysis": analysis,
        },
    )


@login_required
@require_POST
def resume_reanalyze(request, pk):
    """Run extraction, parsing, skill detection and scoring again on the stored file."""
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    try:
        result = process_resume(resume)
    except FileNotFoundError:
        messages.error(request, "The stored file could not be found. Please upload it again.")
        return redirect("resume_detail", pk=resume.pk)

    if result.status == "success":
        messages.success(request, "Resume analyzed again.")
    else:
        messages.warning(request, "The resume was analyzed again, but no text could be extracted.")
    return redirect("resume_detail", pk=resume.pk)


@login_required
def resume_download(request, pk):
    """Serve the original file, only to its owner, always as a download."""
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    try:
        handle = resume.file.open("rb")
    except (FileNotFoundError, ValueError):
        raise Http404("File not found.")
    return FileResponse(handle, as_attachment=True, filename=resume.original_filename)


@login_required
@require_POST
def resume_delete(request, pk):
    resume = get_object_or_404(Resume, pk=pk, user=request.user)
    resume.delete()  # also removes the file from disk (see Resume.delete)
    messages.success(request, "Resume deleted.")
    return redirect("resume_list")