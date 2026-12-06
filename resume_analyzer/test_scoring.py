"""Tests for resume scoring and the analysis views."""
import shutil
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.resume_scoring import analyze_resume

from .models import Resume, ResumeAnalysis, Skill
from .tests import DOCX_TYPE, SAMPLE_LINES, make_docx


def complete_parsed():
    return {
        "name": "Asha Verma",
        "email": "asha.verma@example.com",
        "phone": "+91 91234 56780",
        "summary": ["Backend developer who enjoys building APIs."],
        "education": ["B.Tech in Computer Science"],
        "experience": ["Built an API that served 200 users"],
        "projects": ["Cut report time by 40%", "Handled 1,000 requests per day"],
        "certifications": ["AWS Cloud Practitioner"],
    }


COMPLETE_TEXT = "Asha Verma github.com/asha-verma " + "word " * 200
TEN_SKILLS = [f"Skill{i}" for i in range(10)]


def component(result, key):
    return next(c for c in result["components"] if c["key"] == key)


class ScoringTests(SimpleTestCase):
    def test_complete_resume_scores_100_with_no_suggestions(self):
        result = analyze_resume(COMPLETE_TEXT, complete_parsed(), TEN_SKILLS)
        self.assertEqual(result["score"], 100)
        self.assertEqual(result["suggestions"], [])

    def test_points_available_add_up_to_100_and_score_is_their_sum(self):
        result = analyze_resume("", {}, [])
        self.assertEqual(sum(c["possible"] for c in result["components"]), 100)
        self.assertEqual(result["score"], sum(c["earned"] for c in result["components"]))
        self.assertEqual(result["score"], 0)

    def test_suggestions_are_ordered_by_points_largest_first(self):
        points = [s["points"] for s in analyze_resume("", {}, [])["suggestions"]]
        self.assertTrue(points)
        self.assertEqual(points, sorted(points, reverse=True))

    def test_skill_points_stop_at_ten_skills(self):
        many = analyze_resume("", {}, [f"S{i}" for i in range(15)])
        few = analyze_resume("", {}, ["A", "B", "C"])
        self.assertEqual(component(many, "skills")["earned"], 20)
        self.assertEqual(component(few, "skills")["earned"], 6)

    def test_dates_are_not_counted_as_measurable_results(self):
        parsed = {"projects": ["Built an app, April 2026", "August 2025 - May 2026"]}
        self.assertEqual(component(analyze_resume("", parsed, []), "results")["earned"], 0)

    def test_one_or_two_measurable_lines_earn_partial_credit(self):
        parsed = {"projects": ["Cut report time by 40%"]}
        self.assertEqual(component(analyze_resume("", parsed, []), "results")["earned"], 2)

    def test_contact_suggestion_names_what_is_missing(self):
        parsed = {"name": "Asha Verma", "email": "asha.verma@example.com"}
        result = analyze_resume("Asha Verma", parsed, [])
        suggestion = next(s for s in result["suggestions"] if s["key"] == "contact")
        self.assertIn("phone number", suggestion["detail"])
        self.assertIn("LinkedIn or GitHub link", suggestion["detail"])

    def test_section_flags(self):
        full = analyze_resume(COMPLETE_TEXT, complete_parsed(), TEN_SKILLS)["flags"]
        empty = analyze_resume("", {}, [])["flags"]
        self.assertTrue(all(full.values()))
        self.assertFalse(any(empty.values()))


TEST_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEST_MEDIA)
class AnalysisViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")
        self.bob = User.objects.create_user("bob", "bob@example.com", "pw-Bob-12345")
        Skill.objects.create(name="Django")

    def upload(self, user, lines):
        self.client.force_login(user)
        upload = SimpleUploadedFile("cv.docx", make_docx(lines), content_type=DOCX_TYPE)
        response = self.client.post(reverse("resume_upload"), {"title": "My CV", "file": upload})
        self.assertEqual(response.status_code, 302)
        return Resume.objects.get(user=user)

    def test_upload_creates_an_analysis(self):
        analysis = self.upload(self.alice, SAMPLE_LINES).analysis
        self.assertGreater(analysis.completeness_score, 0)
        self.assertEqual(analysis.skills_count, 1)
        self.assertTrue(analysis.has_education)
        self.assertTrue(analysis.has_experience)
        self.assertTrue(analysis.has_certifications)
        self.assertEqual(len(analysis.score_breakdown["components"]), 9)

    def test_unreadable_resume_has_no_analysis(self):
        resume = self.upload(self.alice, [])
        self.assertEqual(resume.extraction_status, "no_text")
        self.assertFalse(ResumeAnalysis.objects.filter(resume=resume).exists())

    def test_detail_page_explains_the_score_and_is_not_an_ats_claim(self):
        resume = self.upload(self.alice, SAMPLE_LINES)
        response = self.client.get(reverse("resume_detail", args=[resume.pk]))
        self.assertContains(response, "not an ATS score")
        self.assertContains(response, "How your score was calculated")

    def test_reanalyze_rebuilds_the_analysis(self):
        resume = self.upload(self.alice, SAMPLE_LINES)
        ResumeAnalysis.objects.filter(resume=resume).update(completeness_score=0)
        response = self.client.post(reverse("resume_reanalyze", args=[resume.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertGreater(ResumeAnalysis.objects.get(resume=resume).completeness_score, 0)

    def test_reanalyze_needs_post(self):
        resume = self.upload(self.alice, SAMPLE_LINES)
        response = self.client.get(reverse("resume_reanalyze", args=[resume.pk]))
        self.assertEqual(response.status_code, 405)

    def test_other_users_cannot_reanalyze(self):
        resume = self.upload(self.alice, SAMPLE_LINES)
        self.client.force_login(self.bob)
        response = self.client.post(reverse("resume_reanalyze", args=[resume.pk]))
        self.assertEqual(response.status_code, 404)

    def test_dashboard_shows_the_real_score(self):
        self.upload(self.alice, SAMPLE_LINES)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "/100")
        self.assertNotContains(response, "No resumes analyzed yet")

    def test_dashboard_for_a_new_user_shows_the_empty_state(self):
        self.client.force_login(self.bob)
        response = self.client.get(reverse("dashboard"))
        self.assertContains(response, "No resumes analyzed yet")