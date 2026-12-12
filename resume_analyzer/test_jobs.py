"""Tests for job description analysis, matching and the job views."""
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.job_matcher import compare_skills, compute_text_similarity
from analyzer.job_matcher import match_resume_to_job as compute_match
from analyzer.job_parser import parse_job_description

from .models import Job, JobMatch, Resume, Skill
from .services import visible_jobs
from .tests import DOCX_TYPE, SAMPLE_LINES, make_docx

CATALOG = [
    {"name": "Python", "aliases": []},
    {"name": "Django", "aliases": []},
    {"name": "PostgreSQL", "aliases": ["postgres"]},
    {"name": "REST API", "aliases": ["rest apis", "restful api"]},
    {"name": "Docker", "aliases": []},
    {"name": "AWS", "aliases": []},
    {"name": "Java", "aliases": []},
]

SAMPLE_JOB = """Backend Developer
About us
We use Java and Python to build tools for teams.

Requirements
- Bachelor's degree in Computer Science
- 2-4 years of experience with Python and Django
- Strong knowledge of PostgreSQL and REST APIs
- Experience with Docker is a plus

Nice to have
- AWS

Benefits
- Free lunch and a Java themed cafeteria
"""


class JobParserTests(SimpleTestCase):
    def parse(self, text):
        return parse_job_description(text, CATALOG)

    def test_sample_job_is_split_into_required_and_preferred(self):
        parsed = self.parse(SAMPLE_JOB)
        self.assertCountEqual(
            parsed["required_skills"], ["Python", "Django", "PostgreSQL", "REST API"]
        )
        self.assertCountEqual(parsed["preferred_skills"], ["Docker", "AWS"])
        self.assertEqual(parsed["experience_required"], "2-4 years")

    def test_ignored_sections_do_not_add_skills(self):
        parsed = self.parse(
            "About us\nWe use Java and Python.\nBenefits\nFree Docker training\nRequirements\nDjango"
        )
        self.assertEqual(parsed["required_skills"], ["Django"])
        self.assertEqual(parsed["preferred_skills"], [])

    def test_a_plus_on_one_line_makes_that_skill_preferred(self):
        parsed = self.parse("Requirements\nPython\nDocker is a plus")
        self.assertEqual(parsed["required_skills"], ["Python"])
        self.assertEqual(parsed["preferred_skills"], ["Docker"])

    def test_required_wins_when_a_skill_is_in_both_zones(self):
        parsed = self.parse("Requirements\nPython\nNice to have\nPython and Docker")
        self.assertEqual(parsed["required_skills"], ["Python"])
        self.assertEqual(parsed["preferred_skills"], ["Docker"])

    def test_experience_requirement_variants(self):
        cases = {
            "Requirements\n3-5 years of experience in Java": "3-5 years",
            "5+ years of experience": "5+ years",
            "At least 3 years of experience": "3 years",
            "Freshers welcome to apply": "Freshers welcome",
            "We value curiosity": "",
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(self.parse(text)["experience_required"], expected)

    def test_qualifications_are_collected(self):
        parsed = self.parse(SAMPLE_JOB)
        self.assertIn("Bachelor's degree in Computer Science", parsed["qualifications"])


class MatcherTests(SimpleTestCase):
    CORPUS = ["Marketing manager planning brand campaigns", "Accountant preparing tax returns"]

    def test_coverage_ignores_case_and_keeps_the_jobs_spelling(self):
        result = compare_skills(["python", "Django"], ["Python", "Django", "SQL"], [])
        self.assertEqual(result["matched"], ["Python", "Django"])
        self.assertEqual(result["missing"], ["SQL"])
        self.assertEqual(result["coverage"], 66.7)
        self.assertEqual(result["basis"], "required")

    def test_coverage_falls_back_to_preferred_then_to_none(self):
        preferred_only = compare_skills(["Docker"], [], ["Docker", "AWS"])
        self.assertEqual((preferred_only["basis"], preferred_only["coverage"]), ("preferred", 50.0))
        nothing = compare_skills(["Docker"], [], [])
        self.assertEqual((nothing["basis"], nothing["coverage"]), ("none", 0.0))

    def test_preferred_skills_do_not_change_required_coverage(self):
        result = compare_skills(["Python"], ["Python"], ["Docker"])
        self.assertEqual(result["coverage"], 100.0)
        self.assertEqual(result["preferred_missing"], ["Docker"])

    def test_identical_texts_score_near_100(self):
        text = "Python Django PostgreSQL backend developer REST APIs"
        score, _ = compute_text_similarity(text, text, {}, corpus=self.CORPUS)
        self.assertGreater(score, 99)

    def test_texts_with_no_shared_words_score_zero(self):
        score, _ = compute_text_similarity(
            "python django backend developer", "gardening roses tulips soil", {}, corpus=self.CORPUS
        )
        self.assertEqual(score, 0.0)

    def test_a_relevant_resume_scores_higher_than_an_unrelated_one(self):
        job = "Backend developer building Python Django REST APIs with PostgreSQL"
        good = "Python Django developer who built REST APIs on PostgreSQL"
        bad = "Nurse caring for patients in a hospital ward"
        good_score, _ = compute_text_similarity(job, good, {}, corpus=self.CORPUS)
        bad_score, _ = compute_text_similarity(job, bad, {}, corpus=self.CORPUS)
        self.assertGreater(good_score, bad_score)

    def test_sections_are_ranked_by_similarity_and_empty_ones_skipped(self):
        sections = {
            "education": ["Studied literature and poetry"],
            "experience": ["Built Python Django REST APIs"],
            "projects": [],
        }
        _, rows = compute_text_similarity(
            "Python Django REST API developer",
            "Built Python Django REST APIs. Studied literature and poetry",
            sections,
            corpus=self.CORPUS,
        )
        self.assertEqual([row["key"] for row in rows], ["experience", "education"])

    def test_text_similarity_and_skill_coverage_are_independent(self):
        result = compute_match(
            resume_text="gardening roses",
            resume_skills=["Python"],
            resume_sections={},
            job_title="Dev",
            job_text="Python developer",
            required=["Python"],
            preferred=[],
            corpus=self.CORPUS,
        )
        self.assertEqual(result["skill_coverage"], 100.0)
        self.assertEqual(result["text_similarity"], 0.0)


JOB_TEXT = (
    "Requirements\n"
    "- 2 years of experience with Python, Django and PostgreSQL\n"
    "- Docker knowledge\n"
)
TEST_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEST_MEDIA, SEMANTIC_MATCHING_ENABLED=False)
class JobViewTests(TestCase):
    def test_match_page_how_many_skills_were_counted(self):
        match = self.make_match(self.alice)
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "3 of 4")
    def test_match_page_shows_how_many_skills_were_counted(self):
        match = self.make_match(self.alice)
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "3 of 4")
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")
        self.bob = User.objects.create_user("bob", "bob@example.com", "pw-Bob-12345")
        for name in ("Python", "Django", "PostgreSQL", "Docker"):
            Skill.objects.create(name=name)

    def make_resume(self, user):
        self.client.force_login(user)
        upload = SimpleUploadedFile("cv.docx", make_docx(SAMPLE_LINES), content_type=DOCX_TYPE)
        self.client.post(reverse("resume_upload"), {"title": "My CV", "file": upload})
        return Resume.objects.get(user=user)

    def make_job(self, user, title="Backend Developer"):
        self.client.force_login(user)
        response = self.client.post(
            reverse("job_create"),
            {"title": title, "company": "Example Co", "location": "Remote", "description": JOB_TEXT},
        )
        self.assertEqual(response.status_code, 302)
        return Job.objects.get(owner=user, title=title)

    def make_match(self, user):
        resume = self.make_resume(user)
        job = self.make_job(user)
        self.client.post(reverse("job_match", args=[job.pk]), {"resume": resume.pk})
        return JobMatch.objects.get(resume=resume, job=job)

    def test_creating_a_job_extracts_skills_and_experience(self):
        job = self.make_job(self.alice)
        self.assertCountEqual(
            [s.name for s in job.required_skills.all()],
            ["Python", "Django", "PostgreSQL", "Docker"],
        )
        self.assertEqual(job.experience_required, "2 years")

    def test_a_too_short_description_is_rejected(self):
        self.client.force_login(self.alice)
        response = self.client.post(
            reverse("job_create"), {"title": "Dev", "description": "Too short"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Job.objects.count(), 0)

    def test_private_jobs_are_hidden_from_other_users(self):
        job = self.make_job(self.alice)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("job_detail", args=[job.pk])).status_code, 404)
        self.assertNotIn(job, visible_jobs(self.bob))

    def test_sample_jobs_are_visible_to_everyone_but_not_editable(self):
        sample = Job.objects.create(
            title="Sample Role", description="Requirements\n- Python and Django\n" * 3, is_sample=True
        )
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("job_detail", args=[sample.pk])).status_code, 200)
        self.assertEqual(self.client.get(reverse("job_edit", args=[sample.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("job_delete", args=[sample.pk])).status_code, 404)

    def test_match_saves_two_separate_metrics(self):
        match = self.make_match(self.alice)
        self.assertEqual(match.skill_coverage, 75.0)
        self.assertGreaterEqual(match.text_similarity, 0)
        self.assertLessEqual(match.text_similarity, 100)
        self.assertCountEqual(match.matched_skills, ["Python", "Django", "PostgreSQL"])
        self.assertEqual(match.missing_skills, ["Docker"])
        self.assertEqual(match.details["coverage_basis"], "required")

    def test_match_page_shows_both_metrics_separately(self):
        match = self.make_match(self.alice)
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "Text similarity")
        self.assertContains(response, "Skill coverage")
        self.assertContains(response, "75.0%")

    def test_running_a_match_again_updates_instead_of_duplicating(self):
        match = self.make_match(self.alice)
        self.client.post(
            reverse("job_match", args=[match.job.pk]), {"resume": match.resume.pk}
        )
        self.assertEqual(JobMatch.objects.count(), 1)

    def test_cannot_match_with_someone_elses_resume(self):
        alices_resume = self.make_resume(self.alice)
        bobs_job = self.make_job(self.bob)
        response = self.client.post(
            reverse("job_match", args=[bobs_job.pk]), {"resume": alices_resume.pk}
        )
        self.assertEqual(response.status_code, 302)
        self.assertEqual(JobMatch.objects.count(), 0)

    def test_other_users_cannot_see_a_match(self):
        match = self.make_match(self.alice)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("match_detail", args=[match.pk])).status_code, 404)

    def test_editing_a_job_analyzes_it_again(self):
        job = self.make_job(self.alice)
        response = self.client.post(
            reverse("job_edit", args=[job.pk]),
            {
                "title": job.title,
                "company": "Example Co",
                "location": "Remote",
                "description": "Requirements\n- 2 years of experience with Python and Django\n"
                "- Docker is a plus for this role",
            },
        )
        self.assertEqual(response.status_code, 302)
        self.assertCountEqual([s.name for s in job.required_skills.all()], ["Python", "Django"])
        self.assertEqual([s.name for s in job.preferred_skills.all()], ["Docker"])

    def test_deleting_a_job_needs_post_and_the_owner(self):
        job = self.make_job(self.alice)
        url = reverse("job_delete", args=[job.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.post(url).status_code, 404)
        self.client.force_login(self.alice)
        self.assertEqual(self.client.post(url).status_code, 302)
        self.assertFalse(Job.objects.filter(pk=job.pk).exists())

    def test_dashboard_shows_the_match_numbers(self):
        self.make_match(self.alice)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Skill coverage")
        self.assertContains(response, "75%")