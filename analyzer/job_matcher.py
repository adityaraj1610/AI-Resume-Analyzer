"""
Resume-to-job matching.

Pure Python plus scikit-learn: no Django imports.

TWO SEPARATE METRICS, NEVER MERGED INTO ONE NUMBER
    text_similarity  how much the two texts share weighted vocabulary
                     (TF-IDF and cosine similarity), 0 to 100
    skill_coverage   the share of the job's required skills found on the
                     resume, 0 to 100

Neither number predicts a hiring decision.
"""
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

MATCH_VERSION = 1

# Keeps C++, C#, Node.js and similar tokens whole (the default pattern drops them).
TOKEN_PATTERN = r"(?u)\b[A-Za-z][A-Za-z0-9+#]*(?:\.[A-Za-z0-9]+)*"

SECTION_LABELS = {
    "summary": "Summary",
    "experience": "Experience",
    "projects": "Projects",
    "education": "Education",
    "certifications": "Certifications",
}


def _percent(value):
    """Convert 0-1 to a 0-100 number, kept inside the range the database allows."""
    return round(max(0.0, min(100.0, float(value) * 100)), 1)


def _build_vectorizer():
    return TfidfVectorizer(
        lowercase=True,
        stop_words="english",       # ignore words like "the" and "and"
        token_pattern=TOKEN_PATTERN,
        ngram_range=(1, 2),         # single words and two-word phrases
        sublinear_tf=True,          # repeating a word 10 times is not 10 times as important
    )


def compute_text_similarity(job_text, resume_text, sections, corpus=()):
    """
    Return (overall_percent, section_rows).

    The vectorizer learns word weights (IDF) from the job, the resume and the
    extra corpus texts, then each text becomes a vector of weights. Cosine
    similarity compares the angle between two vectors.
    """
    documents = [job_text, resume_text, *corpus]
    vectorizer = _build_vectorizer()
    try:
        matrix = vectorizer.fit_transform(documents)
    except ValueError:  # nothing left after removing stop words
        return 0.0, []

    overall = cosine_similarity(matrix[0], matrix[1])[0][0]

    rows = []
    for key, lines in sections.items():
        section_text = " ".join(lines).strip()
        if not section_text:
            continue
        vector = vectorizer.transform([section_text])
        rows.append(
            {
                "key": key,
                "label": SECTION_LABELS.get(key, key.title()),
                "similarity": _percent(cosine_similarity(matrix[0], vector)[0][0]),
                "lines": len(lines),
            }
        )
    rows.sort(key=lambda row: -row["similarity"])
    return _percent(overall), rows


def compare_skills(resume_skills, required, preferred):
    """
    Compare skill names, ignoring case. Coverage uses the job's required
    skills; if it lists none, its preferred skills; if neither, coverage is 0
    and the basis is "none" so the page can say so honestly.
    """
    have = {name.lower() for name in resume_skills}

    def split(names):
        matched = [name for name in names if name.lower() in have]
        missing = [name for name in names if name.lower() not in have]
        return matched, missing

    if required:
        basis, target = "required", list(required)
    elif preferred:
        basis, target = "preferred", list(preferred)
    else:
        basis, target = "none", []

    matched, missing = split(target)
    coverage = round(len(matched) / len(target) * 100, 1) if target else 0.0
    preferred_matched, preferred_missing = split(preferred) if basis == "required" else ([], [])
    return {
        "basis": basis,
        "matched": matched,
        "missing": missing,
        "coverage": coverage,
        "preferred_matched": preferred_matched,
        "preferred_missing": preferred_missing,
    }


def match_resume_to_job(
    *, resume_text, resume_skills, resume_sections, job_title, job_text,
    required, preferred, corpus=(),
):
    """Run both comparisons and return everything the database needs."""
    job_document = f"{job_title}\n{job_text}".strip()
    text_score, sections = compute_text_similarity(
        job_document, resume_text, resume_sections, corpus
    )
    skills = compare_skills(resume_skills, required, preferred)
    return {
        "text_similarity": text_score,
        "skill_coverage": skills["coverage"],
        "matched_skills": skills["matched"],
        "missing_skills": skills["missing"],
        "details": {
            "version": MATCH_VERSION,
            "coverage_basis": skills["basis"],
            "required_total": len(required),
            "preferred_matched": skills["preferred_matched"],
            "preferred_missing": skills["preferred_missing"],
            "sections": sections,
            "method": {
                "name": "TF-IDF with cosine similarity",
                "terms": "single words and two-word phrases",
                "stop_words": "English stop words removed",
                "sublinear_tf": True,
                "documents_used_for_word_weights": len(corpus) + 2,
            },
        },
    }