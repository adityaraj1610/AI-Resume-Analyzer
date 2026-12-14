"""
Career roadmap: an ordered study plan from skill gaps.

Pure Python. It counts how many of the jobs being compared require each
skill the resume lacks, orders skills by that demand, inserts missing
foundations first, and attaches the hand-written guides from skill_guides.json.

There are NO time estimates and no promises about outcomes: it is a study
order, built from whichever jobs the user can see (the sample jobs are
fictional), not labour-market data.
"""
from .skill_gap import build_skill_gaps

# skill -> skills worth learning first. All names must exist in skills.json.
PREREQUISITES = {
    "Django": ["Python"],
    "Django REST Framework": ["Django"],
    "Flask": ["Python"],
    "FastAPI": ["Python"],
    "Pytest": ["Python"],
    "Pandas": ["Python"],
    "NumPy": ["Python"],
    "Matplotlib": ["Python"],
    "Seaborn": ["Matplotlib"],
    "scikit-learn": ["Python", "NumPy"],
    "Machine Learning": ["Python"],
    "Deep Learning": ["Machine Learning"],
    "NLP": ["Machine Learning"],
    "PyTorch": ["Deep Learning"],
    "TensorFlow": ["Deep Learning"],
    "Keras": ["Deep Learning"],
    "Sentence Transformers": ["NLP"],
    "Spring Boot": ["Java"],
    "Spring": ["Java"],
    "Node.js": ["JavaScript"],
    "Express.js": ["Node.js"],
    "React": ["JavaScript"],
    "Vue.js": ["JavaScript"],
    "TypeScript": ["JavaScript"],
    "Angular": ["TypeScript"],
    "Kubernetes": ["Docker"],
    "CI/CD": ["Git"],
    "GitHub": ["Git"],
    "PostgreSQL": ["SQL"],
    "MySQL": ["SQL"],
    "Microservices": ["REST API"],
}

PHASE_NAMES = ["Start here", "Next", "Later"]


def build_roadmap(
    demand, total_jobs, resume_skills, categories, guides=None, prerequisites=None, steps_per_phase=3
):
    """
    demand         {skill name: number of compared jobs requiring it}
    total_jobs     how many jobs were compared
    resume_skills  names of the skills the resume has
    categories     {skill name: category}
    """
    prerequisites = PREREQUISITES if prerequisites is None else prerequisites
    have = {name.lower() for name in resume_skills}

    ordered, seen = [], set()

    def add(skill, stack=()):
        if skill.lower() in have or skill in seen or skill in stack:
            return
        for needed in prerequisites.get(skill, []):  # foundations go in first
            add(needed, stack + (skill,))
        seen.add(skill)
        ordered.append(skill)

    for skill in sorted(demand, key=lambda name: (-demand[name], name.lower())):
        add(skill)

    steps = []
    for number, skill in enumerate(ordered, start=1):
        guide = build_skill_gaps([skill], [], resume_skills, categories, guides)[0]
        unlocks = [other for other in ordered if skill in prerequisites.get(other, [])]
        count = demand.get(skill, 0)
        if count:
            verb = "requires" if count == 1 else "require"
            noun = "job" if total_jobs == 1 else "jobs"
            why = f"{count} of {total_jobs} {noun} you are comparing {verb} {skill}."
        else:
            why = f"It is a foundation for {', '.join(unlocks)}."
        steps.append(
            {
                "order": number,
                "skill": skill,
                "category": categories.get(skill, ""),
                "kind": "target" if count else "prerequisite",
                "demand": count,
                "why": why,
                "guide_why": guide["why"],
                "topics": guide["topics"],
                "project": guide["project"],
                "guide": guide["guide"],
                "prerequisites": [
                    {"name": needed, "status": "have" if needed.lower() in have else "step"}
                    for needed in prerequisites.get(skill, [])
                ],
                "unlocks": unlocks,
            }
        )

    phases = []
    last = len(PHASE_NAMES) - 1
    for index , name in enumerate(PHASE_NAMES):
        start = index * steps_per_phase
        end = None if index == last else start + steps_per_phase  # the last phase takes the rest
        chunk = steps[start:end]
        if chunk:
            phases.append({"name": name, "steps": chunk})
    return {
        "phases": phases,
        "steps_count": len(steps),
        "total_jobs": total_jobs,
        "demand_table": [
            {"skill": skill, "count": demand[skill]}
            for skill in sorted(demand, key=lambda name: (-demand[name], name.lower()))
        ],
    }