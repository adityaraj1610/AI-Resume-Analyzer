"""Views for job descriptions and resume-to-job matches."""
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .forms import JobForm, MatchForm
from .models import Job, JobMatch
from .services import analyze_job, match_resume_to_job, visible_jobs

MAX_JOBS_PER_USER = 50


@login_required
def job_list(request):
    """The Job Matching hub: all jobs the user can see, plus recent matches."""
    jobs = (
        visible_jobs(request.user)
        .annotate(required_count=Count("required_skills", distinct=True))
        .order_by("is_sample", "-updated_at")
    )
    recent_matches = (
        JobMatch.objects.filter(resume__user=request.user)
        .select_related("resume", "job")
        .order_by("-updated_at")[:10]
    )
    return render(
        request,
        "resume_analyzer/job_list.html",
        {"jobs": jobs, "recent_matches": recent_matches},
    )


@login_required
def job_create(request):
    if request.method == "POST":
        if Job.objects.filter(owner=request.user).count() >= MAX_JOBS_PER_USER:
            messages.error(
                request,
                f"You can save up to {MAX_JOBS_PER_USER} job descriptions. Delete one to add another.",
            )
            return redirect("job_list")

        form = JobForm(request.POST)
        if form.is_valid():
            job = form.save(commit=False)
            job.owner = request.user
            job.is_sample = False
            job.save()
            analyze_job(job)
            messages.success(request, "Job description saved and analyzed.")
            return redirect("job_detail", pk=job.pk)
    else:
        form = JobForm()
    return render(request, "resume_analyzer/job_form.html", {"form": form, "editing": False})


@login_required
def job_edit(request, pk):
    # owner=request.user also blocks editing the shared sample jobs (they have no owner).
    job = get_object_or_404(Job, pk=pk, owner=request.user)
    if request.method == "POST":
        form = JobForm(request.POST, instance=job)
        if form.is_valid():
            form.save()
            analyze_job(job)
            messages.success(request, "Job description updated and analyzed again.")
            return redirect("job_detail", pk=job.pk)
    else:
        form = JobForm(instance=job)
    return render(
        request, "resume_analyzer/job_form.html", {"form": form, "editing": True, "job": job}
    )


@login_required
def job_detail(request, pk):
    job = get_object_or_404(visible_jobs(request.user), pk=pk)
    return render(
        request,
        "resume_analyzer/job_detail.html",
        {
            "job": job,
            "required": job.required_skills.all(),
            "preferred": job.preferred_skills.all(),
            "qualification_lines": [
                line for line in job.qualifications.splitlines() if line.strip()
            ],
            "match_form": MatchForm(request.user),
            "matches": JobMatch.objects.filter(job=job, resume__user=request.user).select_related(
                "resume"
            ),
            "can_edit": job.owner_id == request.user.id,
        },
    )


@login_required
@require_POST
def job_reanalyze(request, pk):
    """Extract the skills again (useful after the skill list grows)."""
    job = get_object_or_404(Job, pk=pk, owner=request.user)
    analyze_job(job)
    messages.success(request, "Job description analyzed again.")
    return redirect("job_detail", pk=job.pk)


@login_required
@require_POST
def job_delete(request, pk):
    job = get_object_or_404(Job, pk=pk, owner=request.user)
    job.delete()  # its matches are removed with it
    messages.success(request, "Job description deleted.")
    return redirect("job_list")


@login_required
@require_POST
def job_match(request, pk):
    """Compare one of the user's resumes with this job."""
    job = get_object_or_404(visible_jobs(request.user), pk=pk)
    form = MatchForm(request.user, request.POST)
    if not form.is_valid():
        messages.error(request, "Choose one of your analyzed resumes.")
        return redirect("job_detail", pk=job.pk)
    match = match_resume_to_job(form.cleaned_data["resume"], job)
    return redirect("match_detail", pk=match.pk)


@login_required
def match_detail(request, pk):
    match = get_object_or_404(
        JobMatch.objects.select_related("resume", "job"), pk=pk, resume__user=request.user
    )
    details = match.details or {}
    sections = details.get("sections", [])
    top = max((row["similarity"] for row in sections), default=0)
    for row in sections:  # bar widths are relative to the best section
        row["bar"] = round(row["similarity"] / top * 100) if top else 0
    return render(
        request,
        "resume_analyzer/match_detail.html",
        {"match": match, "details": details, "sections": sections},
    )