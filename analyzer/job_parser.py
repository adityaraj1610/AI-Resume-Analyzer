"""
Job description analysis.

Pure Python: no Django imports. Finds required skills, preferred skills,
qualifications and the experience requirement in pasted job description text.

HOW IT DECIDES "REQUIRED" OR "PREFERRED"
    1. Headings split the text into zones: "Nice to have" starts a preferred
       zone, "Requirements" a required zone, and "Benefits" or "About us" an
       ignored zone.
    2. A single line can override its zone: "Docker is a plus" is preferred
       even under Requirements.
    3. Text before any heading counts as required, and a skill that appears
       in both places counts as required.
"""
import re

from .skill_extractor import find_skills

MAX_QUALIFICATIONS = 8

_BULLET_RE = re.compile(r"^[\u2022\u25cf\u25aa\u25a0\u25e6\u2023\u00b7\-\u2013\u2014*]+\s*")

_ZONE_HEADINGS = {
    "required": {
        "requirements", "requirement", "required", "required skills",
        "required qualifications", "qualifications", "must have", "must haves",
        "skills required", "skills and qualifications", "key requirements",
        "minimum qualifications", "basic qualifications", "technical requirements",
        "technical skills", "skills", "what you will need", "what you need",
        "what we are looking for", "who you are", "responsibilities",
        "key responsibilities", "role and responsibilities",
        "roles and responsibilities", "about the role", "job description",
        "what you will do", "job summary", "overview",
    },
    "preferred": {
        "preferred", "preferred skills", "preferred qualifications", "nice to have",
        "nice to haves", "good to have", "bonus", "bonus points", "plus",
        "desirable", "desirable skills", "additional skills", "extra credit",
    },
    "ignore": {
        "about us", "about the company", "about company", "company overview",
        "benefits", "perks", "perks and benefits", "what we offer", "why join us",
        "how to apply", "equal opportunity", "equal opportunity employer",
        "our culture", "salary", "compensation",
    },
}
_HEADING_LOOKUP = {
    heading: zone for zone, headings in _ZONE_HEADINGS.items() for heading in headings
}

# For longer headings that end in a colon. The order matters: "Preferred
# qualifications:" must be tried as preferred before "qualification" matches.
_KEYWORD_ZONES = (
    ("preferred", ("nice to have", "good to have", "preferred", "bonus", "desirable")),
    ("ignore", ("benefit", "perks", "we offer", "about us", "about the company", "why join")),
    ("required", ("requirement", "qualification", "must have", "skills", "responsibilit", "looking for")),
)

PREFERRED_CUE_RE = re.compile(
    r"\b(?:nice[- ]to[- ]have|good[- ]to[- ]have|preferred|a plus|is a plus|are a plus|"
    r"bonus|desirable|an advantage|advantageous|optional|not required)\b",
    re.IGNORECASE,
)
DEGREE_RE = re.compile(
    r"\b(?:bachelor(?:['\u2019]s)?|master['\u2019]?s|masters|b\.?\s?tech|m\.?\s?tech|"
    r"b\.?\s?sc|m\.?\s?sc|bca|mca|mba|ph\.?\s?d|degree|diploma)\b",
    re.IGNORECASE,
)
EXP_RANGE_RE = re.compile(
    r"(\d{1,2})\s*(?:-|\u2013|to)\s*(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE
)
EXP_MIN_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE)
FRESHER_RE = re.compile(r"\bfreshers?\b|\bentry[- ]level\b", re.IGNORECASE)


def _heading_zone(line):
    """Return "required", "preferred", "ignore", or None when the line is not a heading."""
    text = line.strip().rstrip(":").strip()
    if not text or len(text) > 70:
        return None
    key = re.sub(r"[^A-Za-z ]", " ", text.replace("&", " and "))
    key = re.sub(r"\s+", " ", key).strip().lower()
    if key in _HEADING_LOOKUP:
        return _HEADING_LOOKUP[key]
    if line.strip().endswith(":"):
        for zone, words in _KEYWORD_ZONES:
            if any(word in key for word in words):
                return zone
    return None


def _find_experience(experience_lines, whole_text):
    for line in experience_lines:
        match = EXP_RANGE_RE.search(line)
        if match:
            return f"{match.group(1)}-{match.group(2)} years"
        match = EXP_MIN_RE.search(line)
        if match:
            number = match.group(1)
            return f"{number}+ years" if "+" in match.group(0) else f"{number} years"
    if FRESHER_RE.search(whole_text):
        return "Freshers welcome"
    return ""


def parse_job_description(text, catalog):
    """
    Analyze a job description.

    text     the pasted description
    catalog  list of {"name": ..., "aliases": [...]} dictionaries (the skill list)

    Returns a dictionary with required_skills, preferred_skills (lists of
    skill names), qualifications (list of lines) and experience_required (text).
    """
    zone = "required"
    required, preferred = {}, {}
    qualifications = []
    experience_lines = []

    for raw_line in text.replace("\r", "\n").split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        new_zone = _heading_zone(line)
        if new_zone:
            zone = new_zone
            continue
        line = _BULLET_RE.sub("", line)
        if not line or zone == "ignore":
            continue

        is_preferred = zone == "preferred" or bool(PREFERRED_CUE_RE.search(line))
        target = preferred if is_preferred else required
        for name, count in find_skills(line, catalog):
            target[name] = target.get(name, 0) + count

        if DEGREE_RE.search(line) and len(qualifications) < MAX_QUALIFICATIONS:
            if line[:200] not in qualifications:
                qualifications.append(line[:200])
        if "experience" in line.lower():
            experience_lines.append(line)

    required_names = sorted(required, key=lambda name: (-required[name], name))
    preferred_names = sorted(
        (name for name in preferred if name not in required),  # required wins
        key=lambda name: (-preferred[name], name),
    )
    return {
        "required_skills": required_names,
        "preferred_skills": preferred_names,
        "qualifications": qualifications,
        "experience_required": _find_experience(experience_lines, text),
    }