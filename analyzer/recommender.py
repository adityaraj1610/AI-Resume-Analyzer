"""
Job recommendations: rank jobs against one resume.

Pure Python plus scikit-learn: no Django imports.

Every job gets the same two SEPARATE numbers as on a match page:
    text_similarity  TF-IDF with cosine similarity, 0 to 100
    skill_coverage   share of the job's required skills found on the resume

The ranking only decides the ORDER of the list. No combined score exists.
Each job is scored against the same word-weight corpus a match page uses (all
the other jobs), so the numbers here equal the numbers on that job's match page.
"""
from .job_matcher import compare_skills, compute_text_similarity

SORT_COVERAGE = "coverage"
SORT_SIMILARITY = "similarity"


def _by_coverage(row):
    """Best coverage first, ties broken by text similarity. No-skill jobs go last."""
    coverage = row["skill_coverage"]
    return (coverage is None, -(coverage or 0), -row["text_similarity"], row["title"].lower())


def _by_similarity(row):
    """Best text similarity first, ties broken by coverage."""
    return (-row["text_similarity"], -(row["skill_coverage"] or 0), row["title"].lower())


_SORT_KEYS = {SORT_COVERAGE: _by_coverage, SORT_SIMILARITY: _by_similarity}


def rank_jobs(resume_text, resume_skills, jobs, all_descriptions, sort=SORT_COVERAGE):
    """
    resume_text       the resume's extracted text
    resume_skills     names of the skills found on the resume
    jobs              list of dicts: id, title, description, required, preferred
    all_descriptions  {job id: description} for EVERY job the user can see (the corpus)
    sort              "coverage" or "similarity"

    Returns one dictionary per job, ranked, each with a "rank" starting at 1.
    """
    rows = []
    for job in jobs:
        corpus = [text for job_id, text in all_descriptions.items() if job_id != job["id"]]
        job_document = f"{job['title']}\n{job['description']}".strip()
        text_score, _ = compute_text_similarity(job_document, resume_text, {}, corpus)
        skills = compare_skills(resume_skills, job["required"], job["preferred"])
        rows.append(
            {
                "id": job["id"],
                "title": job["title"],
                "text_similarity": text_score,
                # None (not 0) when the description names no skills we know,
                # so "unknown" is never mistaken for "you have none of them".
                "skill_coverage": None if skills["basis"] == "none" else skills["coverage"],
                "coverage_basis": skills["basis"],
                "required": list(job["required"]),
                "matched": skills["matched"],
                "missing": skills["missing"],
            }
        )

    rows.sort(key=_SORT_KEYS.get(sort, _by_coverage))
    for position, row in enumerate(rows, start=1):
        row["rank"] = position
    return rows