"""
The bridge between the pure analyzer code and the database.

This is the only place where parsing results are saved to the models.
"""
from django.db import transaction

from analyzer.resume_parser import SUCCESS, extract_text, parse_resume
from analyzer.skill_extractor import find_skills

from .models import ResumeSkill, Skill


def process_resume(resume):
    """Read the stored file, extract text, parse details, detect skills, save all."""
    resume.file.open("rb")
    try:
        data = resume.file.read()
    finally:
        resume.file.close()

    result = extract_text(data, resume.extension)

    parsed = {"extraction_message": result.message, "page_count": result.page_count}
    skills_found = []
    if result.status == SUCCESS:
        parsed.update(parse_resume(result.text))
        catalog = list(Skill.objects.values("name", "aliases"))
        skills_found = find_skills(result.text, catalog)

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
    return result