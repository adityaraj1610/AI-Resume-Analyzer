"""Views for skill gap analysis."""
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, render

from .models import JobMatch
from .services import skill_gaps_for_match


@login_required
def gap_list(request):
    """The Skill Gap hub: the user's matches, each linking to its gap analysis."""
    matches = (
        JobMatch.objects.filter(resume__user=request.user)
        .select_related("resume", "job")
        .order_by("-updated_at")
    )
    return render(request, "resume_analyzer/gap_list.html", {"matches": matches})


@login_required
def match_gaps(request, pk):
    # resume__user=request.user: other people's matches return 404.
    match = get_object_or_404(
        JobMatch.objects.select_related("resume", "job"), pk=pk, resume__user=request.user
    )
    gaps = skill_gaps_for_match(match)
    return render(
        request,
        "resume_analyzer/match_gaps.html",
        {
            "match": match,
            "gaps": gaps,
            "required_count": sum(1 for gap in gaps if gap["kind"] == "required"),
            "preferred_count": sum(1 for gap in gaps if gap["kind"] == "preferred"),
        },
    )