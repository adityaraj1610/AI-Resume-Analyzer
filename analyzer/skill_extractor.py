"""
Find known skills in resume text.

Pure Python: the caller passes in the skill catalog (a list of dicts with
"name" and "aliases"), so this module never touches the database.
"""
import re

# Skills whose canonical name is also an everyday word. The name is matched
# case-sensitively so "We go to market" does not count as the Go language.
# Their aliases (like "golang") are distinctive, so they stay case-insensitive.
CASE_SENSITIVE_SKILLS = {"Go", "Swift", "Spring", "Excel", "Oracle", "Express.js"}

MAX_MENTIONS = 999


def _build_pattern(terms, case_sensitive):
    """
    One regex for a group of terms.

    The lookarounds say "the match must not touch another letter, digit,
    '+' or '#'". That keeps SQL out of PostgreSQL and Java out of JavaScript,
    while still allowing C++, C#, Node.js and "Python,".
    """
    alternatives = "|".join(re.escape(term) for term in sorted(terms, key=len, reverse=True))
    pattern = r"(?<![A-Za-z0-9+#])(?:" + alternatives + r")(?![A-Za-z0-9+#])"
    return re.compile(pattern, 0 if case_sensitive else re.IGNORECASE)


def _patterns_for(skill):
    name = skill["name"]
    aliases = skill.get("aliases") or []
    if name in CASE_SENSITIVE_SKILLS:
        patterns = [_build_pattern([name], case_sensitive=True)]
        if aliases:
            patterns.append(_build_pattern(aliases, case_sensitive=False))
        return patterns
    return [_build_pattern([name, *aliases], case_sensitive=False)]


def find_skills(text, catalog):
    """Return [(skill_name, mentions), ...] sorted by mentions, then name."""
    normalized = re.sub(r"\s+", " ", text)  # "Machine\nLearning" -> "Machine Learning"
    found = []
    for skill in catalog:
        mentions = sum(len(pattern.findall(normalized)) for pattern in _patterns_for(skill))
        if mentions:
            found.append((skill["name"], min(mentions, MAX_MENTIONS)))
    found.sort(key=lambda item: (-item[1], item[0]))
    return found