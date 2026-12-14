"""
Resume bullet improvement hints.

Pure Python. Rule-based: no AI model and no external service.

THE RULE THAT MATTERS: nothing here invents anything. A suggested rewrite is
the user's own sentence with only its weak opening swapped for another verb,
and the page tells the user to use it only if it is true. Numbers, tools and
results are never added. The tool only ASKS whether a real figure exists.
"""
import re
from collections import Counter

from .resume_scoring import METRIC_RE
from .skill_extractor import find_skills

# Verbs that make a line read like an accomplishment. Used to recognize bullets.
STRONG_VERBS = {
    "achieved", "analyzed", "analysed", "applied", "architected", "authored", "automated",
    "built", "calculated", "cleaned", "coded", "collaborated", "communicated", "compared",
    "completed", "configured", "conducted", "consolidated", "contributed", "coordinated",
    "created", "debugged", "delivered", "deployed", "designed", "developed", "diagnosed",
    "documented", "enabled", "engineered", "enhanced", "established", "evaluated",
    "executed", "explored", "extracted", "fixed", "founded", "generated", "implemented",
    "improved", "increased", "integrated", "introduced", "investigated", "launched", "led",
    "maintained", "managed", "mentored", "migrated", "modeled", "modelled", "monitored",
    "optimized", "optimised", "organized", "organised", "performed", "planned", "prepared",
    "presented", "processed", "programmed", "prototyped", "published", "reduced",
    "refactored", "released", "researched", "resolved", "reviewed", "scheduled", "secured",
    "shipped", "simplified", "solved", "streamlined", "supervised", "supported", "taught",
    "tested", "trained", "translated", "updated", "validated", "visualized", "visualised",
    "wrote",
}

# Weak opening -> replacement verbs. No verb here claims leadership or ownership.
SWAPS = {
    "worked on": ["Developed", "Built", "Implemented", "Maintained"],
    "helped with": ["Supported", "Contributed to"],
    "assisted with": ["Supported", "Contributed to"],
    "assisted in": ["Supported", "Contributed to"],
    "involved in": ["Contributed to"],
    "participated in": ["Contributed to"],
    "responsible for": ["Managed", "Maintained"],
    "handled": ["Managed", "Coordinated"],
}
# Vague openings we cannot rewrite safely: we only give advice for these.
ADVICE_ONLY = (
    "worked with", "helped to", "helped", "was part of", "was involved in",
    "tasked with", "in charge of", "duties included", "did", "made",
)

_WEAK_OPENERS = sorted(set(SWAPS) | set(ADVICE_ONLY), key=len, reverse=True)
_WEAK_RE = re.compile(
    r"^(" + "|".join(re.escape(opener) for opener in _WEAK_OPENERS) + r")\b\s*", re.IGNORECASE
)
_FIRST_PERSON_RE = re.compile(r"^I\s+\S")
_GERUND_RE = re.compile(r"[A-Za-z]+ing\b", re.IGNORECASE)

MAX_WORDS = 30
MIN_WORDS = 5
MIN_WORDS_FOR_METRIC_IDEA = 6


def _classify(text):
    """Return ("first_person"|"weak"|"strong", key) or None when the line is not a bullet."""
    if _FIRST_PERSON_RE.match(text):
        return "first_person", None
    weak = _WEAK_RE.match(text)
    if weak:
        return "weak", weak.group(1).lower()
    first = re.match(r"[A-Za-z]+", text)
    if first and first.group(0).lower() in STRONG_VERBS:
        return "strong", first.group(0).lower()
    return None


def _note(level, kind, message):
    return {"level": level, "kind": kind, "message": message}


def _analyze_one(section, text, catalog):
    notes, rewrites = [], []
    working = text
    kind, key = _classify(working)

    if kind == "first_person":
        working = working[1:].lstrip()
        working = working[:1].upper() + working[1:]
        notes.append(_note(
            "suggestion", "first_person",
            'Resume bullets do not need "I" or "my". Start with the action you took.',
        ))
        kind, key = _classify(working)
        if kind == "strong":
            rewrites.append({"verb": "", "text": working})

    if kind == "weak":
        remainder = _WEAK_RE.sub("", working, count=1)  # your words after the opener
        options = SWAPS.get(key)
        gerund = key == "responsible for" and _GERUND_RE.match(remainder)
        label = key.capitalize()
        if options and remainder and not gerund:
            rewrites.extend({"verb": verb, "text": f"{verb} {remainder}"} for verb in options)
            message = (
                f'"{label}" is a weak way to start. Say what you actually did, with a verb that '
                "is true. Pick a rewrite below, or write your own."
            )
        elif options:
            message = (
                f'"{label}" is a weak way to start. Rewrite it so the first word is the action '
                'you took, for example change "testing the API" into "Tested the API".'
            )
        else:
            message = (
                f'"{label}" is vague. Say specifically what you did, starting with a verb such '
                "as Built, Tested or Analyzed, if it is true."
            )
        notes.append(_note("suggestion", "weak_opening", message))

    words = working.split()
    if len(words) > MAX_WORDS:
        notes.append(_note(
            "suggestion", "length",
            f"This bullet has {len(words)} words. Consider splitting it into two shorter bullets.",
        ))
    elif len(words) < MIN_WORDS:
        notes.append(_note(
            "suggestion", "short",
            "This bullet is very short. Add what it was for or which tool you used, if you can.",
        ))

    if len(words) >= MIN_WORDS_FOR_METRIC_IDEA and not METRIC_RE.search(text):
        notes.append(_note(
            "optional", "metric",
            "If this had an effect you can measure, such as users served, time saved or errors "
            "reduced, add the real figure. If you have no real figure, leave it out.",
        ))
    if catalog is not None and not find_skills(text, catalog):
        notes.append(_note(
            "optional", "tool", "Name the main tool or technology you used, if there was one."
        ))

    levels = {note["level"] for note in notes}
    status = "improve" if "suggestion" in levels else "optional" if levels else "good"
    return {
        "section": section,
        "text": text,
        "status": status,
        "notes": notes,
        "rewrites": rewrites,
        "verb": key.capitalize() if kind == "strong" else "",
    }


def extract_bullets(sections):
    """The lines of Experience and Projects that read like accomplishments."""
    found = []
    for section in ("experience", "projects"):
        for line in sections.get(section) or []:
            text = line.strip()
            if text and _classify(text) is not None:
                found.append(text)
    return found


def analyze_bullets(sections, catalog=None):
    """
    sections  {"experience": [lines], "projects": [lines]}
    catalog   optional skill list; when given, bullets naming no tool get an optional idea
    """
    bullets, skipped = [], 0
    for section in ("experience", "projects"):
        for line in sections.get(section) or []:
            text = line.strip()
            if not text:
                continue
            if _classify(text) is None:  # titles, tech lists, dates
                skipped += 1
                continue
            bullets.append(_analyze_one(section, text, catalog))

    statuses = Counter(bullet["status"] for bullet in bullets)
    verbs = Counter(bullet["verb"] for bullet in bullets if bullet["verb"])
    return {
        "bullets": bullets,
        "summary": {
            "total": len(bullets),
            "improve": statuses["improve"],
            "optional": statuses["optional"],
            "good": statuses["good"],
            "skipped": skipped,
            "repeated_verbs": [
                {"verb": verb, "count": count} for verb, count in verbs.most_common() if count >= 3
            ],
        },
    }