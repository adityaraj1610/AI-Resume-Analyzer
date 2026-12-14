"""
The bridge between the pure analyzer code and the database.

This is the only place where analysis results are saved to the models.
"""
from django.conf import settings
from django.db import transaction
from django.db.models import Q
from analyzer.improver import analyze_bullets , extract_bullets
from analyzer.interview import build_interview_questions
from analyzer.roadmap import build_roadmap
from analyzer import semantic_matcher
from analyzer.job_matcher import match_resume_to_job as compute_match
from analyzer.job_parser import parse_job_description
from analyzer.resume_parser import SUCCESS, extract_text, parse_resume
from analyzer.resume_scoring import analyze_resume
from analyzer.skill_extractor import find_skills
from analyzer.skill_gap import build_skill_gaps
from analyzer.recommender import rank_jobs

from .models import Job, JobMatch, ResumeAnalysis, ResumeSkill, Skill

MAX_CORPUS_JOBS = 200
MAX_RANKED_JOBS = 100

def process_resume(resume):
    """
    Read the stored file, then extract text, parse details, detect skills and
    score it. Used for both a first upload and a re-analysis.
    """
    resume.file.open("rb")
    try:
        data = resume.file.read()
    finally:
        resume.file.close()

    result = extract_text(data, resume.extension)

    parsed = {"extraction_message": result.message, "page_count": result.page_count}
    skills_found = []
    analysis = None
    if result.status == SUCCESS:
        parsed.update(parse_resume(result.text))
        catalog = list(Skill.objects.values("name", "aliases"))
        skills_found = find_skills(result.text, catalog)
        analysis = analyze_resume(result.text, parsed, [name for name, _ in skills_found])

    with transaction.atomic():
        resume.extraction_status = result.status
        resume.extracted_text = result.text
        resume.parsed_data = parsed
        resume.save(
            update_fields=["extraction_status", "extracted_text", "parsed_data", "updated_at"]
        )

        # Replace any earlier skill links, then add the fresh ones in one query.
        ResumeSkill.objects.filter(resume=resume).delete()
        by_name = {
            skill.name: skill
            for skill in Skill.objects.filter(name__in=[name for name, _ in skills_found])
        }
        ResumeSkill.objects.bulk_create(
            [
                ResumeSkill(resume=resume, skill=by_name[name], mentions=count)
                for name, count in skills_found
            ]
        )

        if analysis:
            ResumeAnalysis.objects.update_or_create(
                resume=resume,
                defaults={
                    "completeness_score": analysis["score"],
                    "skills_count": analysis["skills_count"],
                    "score_breakdown": {
                        "version": analysis["version"],
                        "word_count": analysis["word_count"],
                        "components": analysis["components"],
                    },
                    "suggestions": analysis["suggestions"],
                    **analysis["flags"],
                },
            )
        else:
            # An unreadable file must not keep a stale score from an earlier analysis.
            ResumeAnalysis.objects.filter(resume=resume).delete()
    return result


# ---------------------------------------------------------------------
# Jobs and matching
# ---------------------------------------------------------------------
def visible_jobs(user):
    """Jobs a user may see: their own saved jobs and the shared sample jobs."""
    return Job.objects.filter(Q(owner=user) | Q(is_sample=True))


def analyze_job(job):
    """Extract skills, qualifications and experience from a job's description and save them."""
    catalog = list(Skill.objects.values("name", "aliases"))
    parsed = parse_job_description(job.description, catalog)

    wanted = parsed["required_skills"] + parsed["preferred_skills"]
    by_name = {skill.name: skill for skill in Skill.objects.filter(name__in=wanted)}

    with transaction.atomic():
        job.qualifications = "\n".join(parsed["qualifications"])
        job.experience_required = parsed["experience_required"]
        job.save(update_fields=["qualifications", "experience_required", "updated_at"])
        job.required_skills.set([by_name[name] for name in parsed["required_skills"]])
        job.preferred_skills.set([by_name[name] for name in parsed["preferred_skills"]])
    return parsed


def _semantic_part(job, resume_text):
    """
    Returns (score or None, details dictionary).

    Semantic matching is optional, so this never raises: switched off or
    unavailable simply means no score, and the rest of the match still works.
    """
    if not getattr(settings, "SEMANTIC_MATCHING_ENABLED", False):
        return None, {"status": "disabled"}
    model_name = getattr(settings, "SEMANTIC_MODEL_NAME", semantic_matcher.DEFAULT_MODEL)
    try:
        result = semantic_matcher.compute_semantic_similarity(
            f"{job.title}\n{job.description}", resume_text, model_name
        )
    except semantic_matcher.SemanticUnavailable as exc:
        return None, {"status": "unavailable", "reason": str(exc)}
    return result["similarity"], {"status": "ok", **result}


def match_resume_to_job(resume, job):
    """
    Compare one resume with one job and save (or update) the JobMatch.

    The word-weight corpus is built only from jobs this user is allowed to
    see. It never includes other users' private jobs or any resumes.
    """
    parsed = resume.parsed_data or {}
    sections = {
        key: parsed.get(key) or []
        for key in ("summary", "experience", "projects", "education", "certifications")
    }
    resume_skills = list(resume.resume_skills.values_list("skill__name", flat=True))
    corpus = list(
        visible_jobs(resume.user)
        .exclude(pk=job.pk)
        .values_list("description", flat=True)[:MAX_CORPUS_JOBS]
    )

    result = compute_match(
        resume_text=resume.extracted_text,
        resume_skills=resume_skills,
        resume_sections=sections,
        job_title=job.title,
        job_text=job.description,
        required=list(job.required_skills.values_list("name", flat=True)),
        preferred=list(job.preferred_skills.values_list("name", flat=True)),
        corpus=corpus,
    )
    semantic_score, semantic_details = _semantic_part(job, resume.extracted_text)

    match, _ = JobMatch.objects.update_or_create(
        resume=resume,
        job=job,
        defaults={
            "text_similarity": result["text_similarity"],
            "semantic_similarity": semantic_score,
            "skill_coverage": result["skill_coverage"],
            "matched_skills": result["matched_skills"],
            "missing_skills": result["missing_skills"],
            "details": {**result["details"], "semantic": semantic_details},
        },
    )
    return match


def skill_gaps_for_match(match):
    """Study guidance for the skills a match found missing."""
    details = match.details or {}
    basis = details.get("coverage_basis", "none")
    if basis == "required":
        required_missing = list(match.missing_skills)
        preferred_missing = list(details.get("preferred_missing", []))
    elif basis == "preferred":
        required_missing, preferred_missing = [], list(match.missing_skills)
    else:
        required_missing, preferred_missing = [], []

    categories = dict(Skill.objects.values_list("name", "category"))
    resume_skills = list(match.resume.resume_skills.values_list("skill__name", flat=True))
    return build_skill_gaps(required_missing, preferred_missing, resume_skills, categories)


def recommend_jobs(resume, query="", skills=(), sort="coverage"):
    """
    Rank the jobs the resume's owner can see against this resume.

    query   text the job title must contain
    skills  skills the job must REQUIRE (all of them)

    The word-weight corpus is always every visible job, never only the
    filtered ones, so the numbers match the ones on a match page.
    """
    visible = list(
        visible_jobs(resume.user)
        .prefetch_related("required_skills", "preferred_skills")[:MAX_CORPUS_JOBS]
    )
    descriptions = {job.pk: job.description for job in visible}

    wanted = {skill.pk for skill in skills}
    query = (query or "").strip().lower()
    candidates = []
    for job in visible:
        if query and query not in job.title.lower():
            continue
        if wanted and not wanted <= {skill.pk for skill in job.required_skills.all()}:
            continue
        candidates.append(job)
    candidates = candidates[:MAX_RANKED_JOBS]

    entries = [
        {
            "id": job.pk,
            "title": job.title,
            "description": job.description,
            "required": sorted((s.name for s in job.required_skills.all()), key=str.lower),
            "preferred": sorted((s.name for s in job.preferred_skills.all()), key=str.lower),
        }
        for job in candidates
    ]
    resume_skills = list(resume.resume_skills.values_list("skill__name", flat=True))
    rows = rank_jobs(resume.extracted_text, resume_skills, entries, descriptions, sort=sort)

    by_id = {job.pk: job for job in candidates}
    for row in rows:
        row["job"] = by_id[row["id"]]
    return rows


# ---------------------------------------------------------------------
# Advanced tools: bullet improver, interview questions, career roadmap
# ---------------------------------------------------------------------
def _resume_sections(resume):
    parsed = resume.parsed_data or {}
    return {
        "experience": parsed.get("experience") or [],
        "projects": parsed.get("projects") or [],
    }


def bullet_improvements_for(resume):
    """Review the resume's own bullet points. Only suggests; never adds content."""
    catalog = list(Skill.objects.values("name", "aliases"))
    return analyze_bullets(_resume_sections(resume), catalog)


def interview_questions_for(resume, job=None):
    """Practice questions from the resume, and from a job when one is given."""
    skills = list(resume.resume_skills.values_list("skill__name", flat=True))
    bullets = extract_bullets(_resume_sections(resume))

    title, required, preferred, missing = "", [], [], []
    if job is not None:
        title = job.title
        required = list(job.required_skills.values_list("name", flat=True))
        preferred = list(job.preferred_skills.values_list("name", flat=True))
        have = {name.lower() for name in skills}
        missing = [name for name in required if name.lower() not in have]
    return build_interview_questions(skills, bullets, title, required, preferred, missing)


def roadmap_for(resume, query=""):
    """
    A study plan from the skills that the jobs this user can see require and
    the resume lacks. It reuses the recommendation filters, so it compares
    exactly the same jobs as the Recommendations page.
    """
    rows = recommend_jobs(resume, query=query)
    comparable = [row for row in rows if row["coverage_basis"] == "required"]
    demand = {}
    for row in comparable:
        for skill in row["missing"]:
            demand[skill] = demand.get(skill, 0) + 1

    categories = dict(Skill.objects.values_list("name", "category"))
    resume_skills = list(resume.resume_skills.values_list("skill__name", flat=True))
    return build_roadmap(demand, len(comparable), resume_skills, categories)