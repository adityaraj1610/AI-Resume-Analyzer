"""Tests for job recommendations and the sample job data."""
import io
import json
import shutil
import tempfile

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.recommender import rank_jobs

from .models import Job, Resume, Skill
from .services import match_resume_to_job
from .tests import DOCX_TYPE, SAMPLE_LINES, make_docx

RESUME_TEXT = "python django postgresql backend developer"
JOBS = [
    {"id": 1, "title": "A", "description": "python django postgresql",
     "required": ["Python", "Django"], "preferred": []},
    {"id": 2, "title": "B", "description": "python django",
     "required": ["Python", "Django", "Docker"], "preferred": []},
    {"id": 3, "title": "C", "description": "gardening roses tulips",
     "required": ["Python", "Django"], "preferred": []},
    {"id": 4, "title": "D", "description": "no listed technologies here",
     "required": [], "preferred": []},
]
DESCRIPTIONS = {job["id"]: job["description"] for job in JOBS}


def rank(sort):
    return rank_jobs(RESUME_TEXT, ["Python", "Django"], JOBS, DESCRIPTIONS, sort=sort)


def quiet(command):
    call_command(command, stdout=io.StringIO())


class RankingTests(SimpleTestCase):
    def test_coverage_order_breaks_ties_with_text_similarity(self):
        rows = rank("coverage")
        # A and C both cover 100%, and A is more similar. B covers 66.7%. D has no skills.
        self.assertEqual([row["title"] for row in rows], ["A", "C", "B", "D"])
        self.assertEqual([row["rank"] for row in rows], [1, 2, 3, 4])

    def test_similarity_order_breaks_ties_with_coverage(self):
        rows = rank("similarity")
        self.assertEqual([row["title"] for row in rows], ["A", "B", "C", "D"])

    def test_a_job_with_no_known_skills_has_no_coverage_not_zero(self):
        row = next(row for row in rank("coverage") if row["title"] == "D")
        self.assertIsNone(row["skill_coverage"])
        self.assertEqual(row["coverage_basis"], "none")

    def test_rows_keep_two_separate_numbers_and_no_combined_score(self):
        row = rank("coverage")[0]
        self.assertIn("text_similarity", row)
        self.assertIn("skill_coverage", row)
        for forbidden in ("score", "overall", "combined", "total"):
            self.assertNotIn(forbidden, row)

    def test_no_jobs_gives_an_empty_list(self):
        self.assertEqual(rank_jobs("some resume text", [], [], {}), [])


class SampleDataTests(SimpleTestCase):
    def test_sample_file_is_well_formed_and_covers_the_six_roles(self):
        path = settings.BASE_DIR / "analyzer" / "data" / "sample_jobs.json"
        entries = json.loads(path.read_text(encoding="utf-8"))
        pairs = {(entry["title"], entry["company"]) for entry in entries}
        self.assertEqual(len(pairs), len(entries))  # no duplicate title and company
        for entry in entries:
            self.assertTrue(entry["title"] and entry["company"] and entry["lines"])
        titles = " | ".join(entry["title"] for entry in entries)
        for role in (
            "Python Developer", "Java Developer", "Backend Developer",
            "Data Analyst", "Machine Learning Engineer", "Software Engineer",
        ):
            self.assertIn(role, titles)


class SampleJobCommandTests(TestCase):
    def setUp(self):
        quiet("load_skills")
        path = settings.BASE_DIR / "analyzer" / "data" / "sample_jobs.json"
        self.entry_count = len(json.loads(path.read_text(encoding="utf-8")))

    def test_command_loads_shared_sample_jobs_with_no_owner(self):
        quiet("load_sample_jobs")
        samples = Job.objects.filter(is_sample=True, owner__isnull=True)
        self.assertEqual(samples.count(), self.entry_count)
        self.assertFalse(Job.objects.filter(is_sample=True, owner__isnull=False).exists())

    def test_running_the_command_twice_does_not_duplicate_jobs(self):
        quiet("load_sample_jobs")
        quiet("load_sample_jobs")
        self.assertEqual(Job.objects.filter(is_sample=True).count(), self.entry_count)

    def test_every_sample_job_has_required_skills(self):
        quiet("load_sample_jobs")
        for job in Job.objects.filter(is_sample=True):
            self.assertGreater(job.required_skills.count(), 0, job.title)


TEST_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEST_MEDIA, SEMANTIC_MATCHING_ENABLED=False)
class RecommendationViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")
        self.bob = User.objects.create_user("bob", "bob@example.com", "pw-Bob-12345")
        quiet("load_skills")
        quiet("load_sample_jobs")

    def make_resume(self, user):
        self.client.force_login(user)
        upload = SimpleUploadedFile("cv.docx", make_docx(SAMPLE_LINES), content_type=DOCX_TYPE)
        self.client.post(reverse("resume_upload"), {"title": "My CV", "file": upload})
        return Resume.objects.get(user=user)

    def test_login_is_required(self):
        response = self.client.get(reverse("recommendations"))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login/"))

    def test_a_user_without_a_resume_sees_the_empty_state(self):
        self.client.force_login(self.bob)
        response = self.client.get(reverse("recommendations"))
        self.assertContains(response, "Upload a resume")

    def test_sample_jobs_are_ranked_by_coverage(self):
        self.make_resume(self.alice)
        rows = self.client.get(reverse("recommendations")).context["rows"]
        self.assertEqual(len(rows), 12)
        self.assertEqual([row["rank"] for row in rows], list(range(1, 13)))
        values = [row["skill_coverage"] for row in rows if row["skill_coverage"] is not None]
        self.assertEqual(values, sorted(values, reverse=True))

    def test_title_filter(self):
        self.make_resume(self.alice)
        rows = self.client.get(reverse("recommendations"), {"q": "analyst"}).context["rows"]
        self.assertEqual(len(rows), 2)
        self.assertTrue(all("analyst" in row["job"].title.lower() for row in rows))

    def test_required_skill_filter(self):
        self.make_resume(self.alice)
        python = Skill.objects.get(name="Python")
        rows = self.client.get(reverse("recommendations"), {"skills": python.pk}).context["rows"]
        self.assertTrue(rows)
        self.assertTrue(all("Python" in row["required"] for row in rows))

    def test_other_users_private_jobs_never_appear(self):
        Job.objects.create(
            owner=self.bob, title="Secret Role", description="Requirements\n- Python and Django"
        )
        self.make_resume(self.alice)
        response = self.client.get(reverse("recommendations"))
        self.assertNotContains(response, "Secret Role")

    def test_another_users_resume_cannot_be_ranked(self):
        bobs_resume = self.make_resume(self.bob)
        self.make_resume(self.alice)
        response = self.client.get(reverse("recommendations"), {"resume": bobs_resume.pk})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context["rows"], [])

    def test_numbers_agree_with_the_match_page(self):
        resume = self.make_resume(self.alice)
        row = self.client.get(reverse("recommendations")).context["rows"][0]
        match = match_resume_to_job(resume, row["job"])
        self.assertEqual(match.text_similarity, row["text_similarity"])
        self.assertEqual(match.skill_coverage, row["skill_coverage"])

    def test_page_says_the_jobs_are_not_live_vacancies(self):
        self.make_resume(self.alice)
        response = self.client.get(reverse("recommendations"))
        self.assertContains(response, "not live vacancies")

    def test_dashboard_shows_top_recommended_roles(self):
        self.make_resume(self.alice)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "Top recommended roles")