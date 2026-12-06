"""
Resume completeness scoring.

Pure Python: no Django imports. The inputs are the clean resume text, the
dictionary from resume_parser.parse_resume, and the names of detected skills.

HOW THE SCORE WORKS
    The score is out of 100 and is the plain sum of nine checks. Every check
    records what it looked for, what it found, and the points it earned, so
    the page can show exactly where each point came from.

THIS IS NOT AN ATS SCORE. It measures how complete the resume looks by this
project's own rules. Real applicant tracking systems work differently and do
not publish their rules.
"""
import re

SCORE_VERSION = 1

# ---------------------------------------------------------------------
# The rubric. Change a weight here and everything else follows.
# ---------------------------------------------------------------------
CONTACT_POINTS = {"name": 4, "email": 4, "phone": 4, "link": 3}
SKILL_POINTS_EACH = 2
SKILLS_FOR_FULL_SCORE = 10
SECTION_POINTS = {
    "summary": 5,
    "education": 15,
    "experience": 15,
    "projects": 15,
    "certifications": 5,
}
LENGTH_POINTS = 5
RESULTS_POINTS = 5

LINK_RE = re.compile(r"(?:linkedin\.com|github\.com|gitlab\.com|bitbucket\.org)/", re.IGNORECASE)

# A percentage, or a number with a unit. Dates like "April 2026" do NOT match.
METRIC_RE = re.compile(
    r"\d+(?:\.\d+)?\s?%"
    r"|\b\d[\d,]*\+?\s?(?:users|customers|clients|requests|records|applications|apps|"
    r"models|members|students|projects|endpoints|apis|tests|features|datasets|rows|"
    r"ms|seconds|hours)\b",
    re.IGNORECASE,
)

_SECTION_INFO = {
    "summary": ("Summary", "A Summary, Profile or Objective section"),
    "education": ("Education", "An Education section"),
    "experience": ("Experience", "An Experience, Internship or Work History section"),
    "projects": ("Projects", "A Projects section"),
    "certifications": ("Certifications", "A Certifications or Courses section"),
}


def _make(key, label, possible, earned, checked, result, **extra):
    if earned >= possible:
        status = "full"
    elif earned > 0:
        status = "partial"
    else:
        status = "missing"
    return {
        "key": key,
        "label": label,
        "possible": possible,
        "earned": earned,
        "status": status,
        "checked": checked,
        "result": result,
        **extra,
    }


# ---------------------------------------------------------------------
# The nine checks
# ---------------------------------------------------------------------
def _check_contact(text, parsed):
    present = {
        "name": bool(parsed.get("name")),
        "email": bool(parsed.get("email")),
        "phone": bool(parsed.get("phone")),
        "link": bool(LINK_RE.search(text)),
    }
    labels = {
        "name": "name",
        "email": "email",
        "phone": "phone number",
        "link": "LinkedIn or GitHub link",
    }
    earned = sum(CONTACT_POINTS[key] for key, ok in present.items() if ok)
    found = [labels[key] for key, ok in present.items() if ok]
    missing = [labels[key] for key, ok in present.items() if not ok]

    result = "Found: " + (", ".join(found) if found else "nothing")
    if missing:
        result += ". Missing: " + ", ".join(missing)
    checked = (
        f"Name ({CONTACT_POINTS['name']} points), email ({CONTACT_POINTS['email']}), "
        f"phone number ({CONTACT_POINTS['phone']}) and a LinkedIn or GitHub link "
        f"({CONTACT_POINTS['link']})"
    )
    return _make(
        "contact", "Contact details", sum(CONTACT_POINTS.values()),
        earned, checked, result, missing=missing,
    )


def _check_skills(skill_names):
    count = len(skill_names)
    possible = SKILLS_FOR_FULL_SCORE * SKILL_POINTS_EACH
    earned = min(count, SKILLS_FOR_FULL_SCORE) * SKILL_POINTS_EACH
    checked = (
        f"Skills from our skill list: {SKILL_POINTS_EACH} points each, "
        f"up to {SKILLS_FOR_FULL_SCORE} skills"
    )
    result = f"{count} skill{'s' if count != 1 else ''} detected"
    return _make("skills", "Technical skills", possible, earned, checked, result)


def _check_section(key, parsed):
    label, description = _SECTION_INFO[key]
    possible = SECTION_POINTS[key]
    lines = parsed.get(key) or []
    earned = possible if lines else 0
    result = f"Found, {len(lines)} lines" if lines else "Not detected"
    return _make(key, label, possible, earned, f"{description} ({possible} points)", result)


def _check_length(word_count):
    if 150 <= word_count <= 900:
        earned, note = LENGTH_POINTS, "a good length"
    elif 80 <= word_count < 150:
        earned, note = 2, "a little short"
    elif 900 < word_count <= 1300:
        earned, note = 2, "a little long"
    elif word_count < 80:
        earned, note = 0, "too short"
    else:
        earned, note = 0, "too long"
    checked = (
        f"150 to 900 words earns {LENGTH_POINTS} points. "
        "Somewhat shorter or longer earns 2"
    )
    return _make(
        "length", "Length", LENGTH_POINTS, earned, checked,
        f"{word_count} words, {note}", words=word_count,
    )


def _check_results(parsed):
    lines = list(parsed.get("experience") or []) + list(parsed.get("projects") or [])
    count = sum(1 for line in lines if METRIC_RE.search(line))
    if count >= 3:
        earned = RESULTS_POINTS
    elif count >= 1:
        earned = 2
    else:
        earned = 0
    checked = (
        "Experience or project lines containing a percentage or a number with a unit "
        f"(users, requests, and so on). 3 or more earns {RESULTS_POINTS} points, 1 or 2 earns 2"
    )
    return _make(
        "results", "Measurable results", RESULTS_POINTS, earned, checked,
        f"{count} line{'s' if count != 1 else ''} with measurable results",
    )


# ---------------------------------------------------------------------
# Suggestions: one per check that did not earn full points
# ---------------------------------------------------------------------
def _priority(points):
    if points >= 10:
        return "high"
    if points >= 5:
        return "medium"
    return "low"


def _suggestion_text(component, parsed):
    key = component["key"]

    if key == "contact":
        return (
            "Complete your contact details",
            "Missing: " + ", ".join(component["missing"]) + ". Put these in plain text at the "
            "top of your resume, not inside images or text boxes.",
        )
    if key == "skills":
        found = component["earned"] // SKILL_POINTS_EACH
        if found == 0:
            detail = (
                "No skills from our list were detected. Add a Skills section listing the "
                "technologies you have really used."
            )
        else:
            detail = (
                f"{found} skills were detected, and {SKILLS_FOR_FULL_SCORE} earn full points. "
                "List more of the tools you have really used in a clear Skills section. Only "
                "include skills you could talk about in an interview."
            )
        return "Show more of your technical skills", detail
    if key == "summary":
        return (
            "Add a short summary",
            "Two or three lines naming the role you want and your strongest skills help a "
            "reader decide quickly.",
        )
    if key == "education":
        return (
            "Add an Education section",
            "Include your degree, institution and years. A heading called Education is "
            "detected most reliably.",
        )
    if key == "experience":
        if parsed.get("projects"):
            detail = (
                "No Experience section was detected. Your projects already show practical work. "
                "If you also have internships, freelance work, training or volunteering, list it "
                "under a heading like Experience or Internships. Do not invent experience."
            )
        else:
            detail = (
                "No Experience section was detected. If you have internships, freelance work, "
                "training or volunteering, list it under a heading like Experience or "
                "Internships. If you have none yet, add real projects instead."
            )
        return "Add an Experience section if you have relevant experience", detail
    if key == "projects":
        return (
            "Add a Projects section",
            "For technical roles, two to four projects that name the technologies you used and "
            "what you built are valuable, especially with little work experience.",
        )
    if key == "certifications":
        return (
            "List certifications or courses you completed",
            "Only include ones you actually hold or finished.",
        )
    if key == "length":
        words = component["words"]
        if words < 150:
            detail = (
                f"Your resume has {words} words. Add the details a reader needs: what you built, "
                "which tools you used, and what came of it."
            )
        else:
            detail = (
                f"Your resume has {words} words. Most resumes work best at one or two pages. "
                "Trim older or less relevant details."
            )
        return "Adjust the length of your resume", detail
    if key == "results":
        return (
            "Add measurable results where you honestly can",
            "Numbers make impact concrete, for example 'reduced page load time by 30%' or "
            "'served 200 users'. Use only real figures, and skip this if you do not have them.",
        )
    return None


def _build_suggestions(components, parsed):
    suggestions = []
    for component in components:
        gap = component["possible"] - component["earned"]
        if gap <= 0:
            continue
        text = _suggestion_text(component, parsed)
        if text is None:
            continue
        title, detail = text
        suggestions.append(
            {
                "key": component["key"],
                "title": title,
                "detail": detail,
                "points": gap,
                "priority": _priority(gap),
            }
        )
    suggestions.sort(key=lambda item: -item["points"])  # biggest gains first
    return suggestions


# ---------------------------------------------------------------------
# Public function
# ---------------------------------------------------------------------
def analyze_resume(text, parsed, skill_names):
    """
    Score a resume.

    text         clean extracted text
    parsed       dictionary from parse_resume()
    skill_names  names of the skills found in the text
    """
    word_count = len(text.split())

    components = [
        _check_contact(text, parsed),
        _check_section("summary", parsed),
        _check_skills(skill_names),
        _check_section("education", parsed),
        _check_section("experience", parsed),
        _check_section("projects", parsed),
        _check_section("certifications", parsed),
        _check_length(word_count),
        _check_results(parsed),
    ]

    return {
        "version": SCORE_VERSION,
        "score": sum(component["earned"] for component in components),
        "components": components,
        "suggestions": _build_suggestions(components, parsed),
        "skills_count": len(skill_names),
        "word_count": word_count,
        "flags": {
            "has_education": bool(parsed.get("education")),
            "has_experience": bool(parsed.get("experience")),
            "has_projects": bool(parsed.get("projects")),
            "has_certifications": bool(parsed.get("certifications")),
        },
    }