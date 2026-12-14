"""
Interview question generator.

Pure Python. Rule-based: questions come from hand-written banks and from the
user's own resume text. No AI model and no external service.

NOTHING IS ASSUMED ABOUT THE USER. Skill questions are only asked for skills
the resume lists. A skill the job requires but the resume lacks gets an honest
question that says so ("not on your resume").
"""
import re

CAT_SKILLS = "Skills on your resume"
CAT_PROJECTS = "Your projects and experience"
CAT_GAPS = "Gaps for this role"
CAT_ROLE = "About the role"
CAT_BEHAVIORAL = "Behavioral"

MAX_SKILL_QUESTIONS = 8
MAX_BULLET_QUESTIONS = 4
MAX_GAP_QUESTIONS = 4

SKILL_BANK = {
    "Python": [
        "What is the difference between a list and a tuple in Python, and when would you choose each?",
        "How do decorators work in Python? Describe one you have written or read.",
    ],
    "Java": [
        "What is the difference between an interface and an abstract class in Java?",
        "How does garbage collection work in Java, at a high level?",
    ],
    "SQL": [
        "What is the difference between an INNER JOIN and a LEFT JOIN? Give an example.",
        "When would you add an index to a table, and what does it cost?",
    ],
    "Django": [
        "Walk me through what happens in Django from the moment a request arrives until a response is sent.",
        "What problem do migrations solve, and what happens if two developers create conflicting ones?",
    ],
    "REST API": [
        "Which HTTP methods are idempotent, and why does that matter when designing an API?",
        "How would you design the error responses of an API so that clients can handle them well?",
    ],
    "PostgreSQL": [
        "What is a transaction, and what do the ACID properties guarantee?",
        "A query is slow. How would you find out why?",
    ],
    "MySQL": [
        "What is a foreign key, and what does it protect you from?",
        "How would you design tables for a one-to-many relationship?",
    ],
    "Git": [
        "What is the difference between merging and rebasing? When would you use each?",
        "How do you resolve a merge conflict?",
    ],
    "Docker": [
        "What is the difference between a Docker image and a container?",
        "Why would you use Docker Compose?",
    ],
    "JavaScript": [
        "What is the difference between var, let and const?",
        "How do promises relate to async and await?",
    ],
    "React": [
        "What is the difference between state and props?",
        "Why do items in a list need a key?",
    ],
    "CSS": [
        "What is the CSS box model?",
        "When would you use flexbox, and when would you use grid?",
    ],
    "Pandas": [
        "How would you handle missing values in a DataFrame?",
        "What is the difference between merging and concatenating DataFrames?",
    ],
    "Machine Learning": [
        "What is overfitting, and how can you detect it?",
        "How do you choose an evaluation metric for a problem?",
    ],
    "scikit-learn": [
        "Why do we split data into training and test sets?",
        "What problem does a Pipeline help you avoid?",
    ],
    "Data Structures": [
        "When would you use a hash map instead of a list?",
        "What is the difference between a stack and a queue?",
    ],
    "Algorithms": [
        "What is Big-O notation? Give an example of linear time and of logarithmic time.",
        "How does binary search work, and what does it require of the data?",
    ],
    "OOP": [
        "Explain encapsulation, inheritance and polymorphism with an example.",
        "When would you prefer composition over inheritance?",
    ],
    "Linux": [
        "What do the permissions in a listing like rwxr-xr-x mean?",
        "How would you find which process is using a particular port?",
    ],
    "AWS": [
        "What is the difference between EC2 and S3?",
        "What is IAM used for?",
    ],
    "Kotlin": [
        "How does Kotlin handle null safety, and why does it matter?",
        "What is a coroutine, at a high level?",
    ],
}

GENERIC_SKILL = (
    "Where have you used {skill}? Describe what you built with it and what you would do differently now."
)
BULLET_TEMPLATES = [
    'Your resume says: "{bullet}" Walk me through how you did this, step by step.',
    'Your resume says: "{bullet}" What was the hardest problem you hit, and how did you solve it?',
    'Your resume says: "{bullet}" If you did it again, what would you do differently?',
    'Your resume says: "{bullet}" How did you check that it worked?',
]
GAP_TEMPLATE = (
    "The role asks for {skill}, which is not on your resume. "
    "How would you get productive with it in your first month?"
)
ROLE_BANK = {
    "backend": [
        "How would you design a REST API for a library system? Which endpoints and status codes would you use?",
        "How do you handle authentication and authorization in a web service?",
        "An endpoint has become slow. How would you find the cause?",
    ],
    "data": [
        "How would you approach a dataset with many missing values?",
        "How do you decide which chart to use for a business question?",
        "When can an average mislead, and what would you use instead?",
    ],
    "ml": [
        "How do you avoid data leakage when evaluating a model?",
        "Explain precision and recall, and when you would favor each.",
        "How would you explain a model's prediction to a non-technical colleague?",
    ],
    "general": [
        "Explain a technical idea you know well to someone with no technical background.",
        "How do you debug a problem when you have no idea where to start?",
        "How do you decide that code is ready for someone else to review?",
    ],
}
BEHAVIORAL = [
    "Tell me about a time you had to learn something new quickly. What did you do?",
    "Describe a disagreement in a team project and how it was resolved.",
    "Tell me about a mistake you made and what you changed afterwards.",
]


def role_family(title):
    """Pick a question bank from the job title: ml, data, backend or general."""
    text = (title or "").lower()
    if re.search(r"machine learning|\bml\b|data scien|\bai\b", text):
        return "ml"
    if re.search(r"data|analyst|analytics|\bbi\b", text):
        return "data"
    if re.search(r"backend|back-end|python|java|\bapi\b|django|server", text):
        return "backend"
    return "general"


def build_interview_questions(
    resume_skills, bullets=(), job_title="", required=(), preferred=(), missing_required=()
):
    """
    resume_skills     names of the skills found on the resume
    bullets           the user's own accomplishment lines
    job_title         optional target job title
    required          skills the job requires
    preferred         skills the job prefers
    missing_required  required skills the resume lacks

    Returns a list of dictionaries (category, question, skill, source), grouped
    by category in a fixed order.
    """
    questions, seen = [], set()

    def add(category, text, skill="", source=""):
        if text in seen:
            return False
        seen.add(text)
        questions.append({"category": category, "question": text, "skill": skill, "source": source})
        return True

    required_lower = {name.lower() for name in required}
    preferred_lower = {name.lower() for name in preferred}

    def priority(item):
        index, skill = item
        lowered = skill.lower()
        rank = 0 if lowered in required_lower else 1 if lowered in preferred_lower else 2
        return (rank, index)

    # Skills the role wants come first, then the rest in their original order.
    ordered = [skill for _, skill in sorted(enumerate(resume_skills), key=priority)]
    asked = generic = 0
    for skill in ordered:
        if asked >= MAX_SKILL_QUESTIONS:
            break
        bank = SKILL_BANK.get(skill)
        relevant = skill.lower() in required_lower or skill.lower() in preferred_lower
        source = f"You list {skill}" + (" and the role wants it" if relevant else "")
        if bank:
            for text in (bank[:2] if relevant else bank[:1]):
                if asked < MAX_SKILL_QUESTIONS and add(CAT_SKILLS, text, skill, source):
                    asked += 1
        elif generic < 2 and add(CAT_SKILLS, GENERIC_SKILL.format(skill=skill), skill, f"You list {skill}"):
            asked += 1
            generic += 1

    for index, bullet in enumerate(list(bullets)[:MAX_BULLET_QUESTIONS]):
        template = BULLET_TEMPLATES[index % len(BULLET_TEMPLATES)]
        add(CAT_PROJECTS, template.format(bullet=bullet[:200]), "", "Quoted from your resume")

    if job_title:
        for skill in list(missing_required)[:MAX_GAP_QUESTIONS]:
            add(CAT_GAPS, GAP_TEMPLATE.format(skill=skill), skill,
                "A skill this role requires that is not on your resume")
        for text in ROLE_BANK[role_family(job_title)]:
            add(CAT_ROLE, text, "", f"Common for {job_title} roles")

    for text in BEHAVIORAL:
        add(CAT_BEHAVIORAL, text, "", "Common in any interview")
    return questions