"""Tests for skill gaps and semantic matching."""
import json
import shutil
import tempfile
from unittest.mock import patch

import numpy as np
from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.semantic_matcher import (
    SemanticUnavailable,
    compute_semantic_similarity,
    score_from_vectors,
    split_into_chunks,
)
from analyzer.skill_gap import build_skill_gaps

from .models import Job, JobMatch, Resume, Skill
from .test_jobs import JOB_TEXT
from .tests import DOCX_TYPE, SAMPLE_LINES, make_docx

GUIDES = {
    "skills": {
        "Docker": {"why": "Docker packages apps.", "topics": ["Images"], "project": "Containerize an app."}
    },
    "categories": {
        "DevOps and Cloud": {"why": "Cloud skills help you ship.", "topics": ["Basics"], "project": "Deploy something."}
    },
}
CATEGORIES = {
    "Docker": "DevOps and Cloud",
    "AWS": "DevOps and Cloud",
    "Kubernetes": "DevOps and Cloud",
    "Python": "Programming Languages",
}


class SkillGapTests(SimpleTestCase):
    def test_required_gaps_come_first_with_higher_priority(self):
        gaps = build_skill_gaps(["Docker"], ["AWS"], [], CATEGORIES, guides=GUIDES)
        self.assertEqual([g["skill"] for g in gaps], ["Docker", "AWS"])
        self.assertEqual([g["priority"] for g in gaps], ["high", "medium"])
        self.assertEqual([g["kind"] for g in gaps], ["required", "preferred"])

    def test_specific_guide_is_used_when_available(self):
        gap = build_skill_gaps(["Docker"], [], [], CATEGORIES, guides=GUIDES)[0]
        self.assertEqual(gap["guide"], "specific")
        self.assertEqual(gap["why"], "Docker packages apps.")
        self.assertIn("requirement", gap["context"])

    def test_category_guide_is_the_fallback(self):
        gap = build_skill_gaps(["AWS"], [], [], CATEGORIES, guides=GUIDES)[0]
        self.assertEqual(gap["guide"], "general")
        self.assertEqual(gap["why"], "Cloud skills help you ship.")

    def test_unknown_skill_still_gets_generic_guidance(self):
        gap = build_skill_gaps(["Zig"], [], [], {}, guides=GUIDES)[0]
        self.assertEqual(gap["guide"], "general")
        self.assertTrue(gap["topics"])
        self.assertTrue(gap["project"])

    def test_related_skills_come_from_the_same_category(self):
        gap = build_skill_gaps(
            ["Docker"], [], ["Kubernetes", "Python"], CATEGORIES, guides=GUIDES
        )[0]
        self.assertEqual(gap["related_skills"], ["Kubernetes"])

    def test_guide_data_is_complete_and_matches_the_skill_list(self):
        folder = settings.BASE_DIR / "analyzer" / "data"
        guides = json.loads((folder / "skill_guides.json").read_text(encoding="utf-8"))
        catalog = json.loads((folder / "skills.json").read_text(encoding="utf-8"))
        names = {skill for group in catalog.values() for skill in group}

        # A typo in a guide name would silently never match, so check every one.
        self.assertEqual(set(guides["skills"]) - names, set())
        self.assertEqual(set(catalog) - set(guides["categories"]), set())
        for guide in [*guides["skills"].values(), *guides["categories"].values()]:
            self.assertTrue(guide["why"])
            self.assertTrue(guide["topics"])
            self.assertTrue(guide["project"])


class SemanticMathTests(SimpleTestCase):
    def test_chunks_respect_the_word_limit(self):
        text = "\n".join(["word"] * 200)
        chunks = split_into_chunks(text)
        self.assertTrue(all(len(chunk.split()) <= 60 for chunk in chunks))
        self.assertEqual(sum(len(chunk.split()) for chunk in chunks), 200)

    def test_a_single_very_long_line_is_split(self):
        chunks = split_into_chunks("word " * 130)
        self.assertEqual([len(chunk.split()) for chunk in chunks], [60, 60, 10])

    def test_empty_text_gives_no_chunks(self):
        self.assertEqual(split_into_chunks(""), [])
        self.assertEqual(split_into_chunks("  \n \n"), [])

    def test_score_is_the_mean_of_each_job_passages_best_match(self):
        result = score_from_vectors(
            [[1, 0], [0, 1]], [[1, 0], [0.6, 0.8]], ["j1", "j2"], ["r1", "r2"]
        )
        self.assertEqual(result["similarity"], 90.0)  # mean of 1.0 and 0.8

    def test_top_pairs_are_sorted_best_first(self):
        result = score_from_vectors(
            [[1, 0], [0, 1]], [[1, 0], [0.6, 0.8]], ["j1", "j2"], ["r1", "r2"]
        )
        self.assertEqual([pair["job"] for pair in result["top_pairs"]], ["j1", "j2"])
        self.assertEqual(result["top_pairs"][0]["resume"], "r1")

    def test_opposite_meaning_is_clamped_to_zero(self):
        result = score_from_vectors([[1, 0]], [[-1, 0]], ["j"], ["r"])
        self.assertEqual(result["similarity"], 0.0)

    def test_compute_uses_the_model_and_reports_chunk_counts(self):
        class FakeModel:
            def encode(self, texts, normalize_embeddings=True, show_progress_bar=False):
                return np.array([[1.0, 0.0]] * len(texts))

        with patch("analyzer.semantic_matcher.load_model", return_value=FakeModel()):
            result = compute_semantic_similarity("Python backend developer", "Built Python backend services")
        self.assertEqual(result["similarity"], 100.0)
        self.assertEqual((result["job_chunks"], result["resume_chunks"]), (1, 1))

    def test_a_model_failure_becomes_semantic_unavailable(self):
        class BrokenModel:
            def encode(self, *args, **kwargs):
                raise RuntimeError("boom")

        with patch("analyzer.semantic_matcher.load_model", return_value=BrokenModel()):
            with self.assertRaises(SemanticUnavailable):
                compute_semantic_similarity("Python developer", "Python resume text")

    def test_not_enough_text_is_unavailable(self):
        with self.assertRaises(SemanticUnavailable):
            compute_semantic_similarity("", "some resume text")


FAKE_SEMANTIC = {
    "similarity": 61.2,
    "model": "test-model",
    "job_chunks": 1,
    "resume_chunks": 2,
    "top_pairs": [
        {"job": "Python and Django experience", "resume": "Built APIs with Django", "similarity": 61.2}
    ],
}
TEST_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEST_MEDIA, SEMANTIC_MATCHING_ENABLED=False)
class SemanticAndGapViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")
        self.bob = User.objects.create_user("bob", "bob@example.com", "pw-Bob-12345")
        for name in ("Python", "Django", "PostgreSQL", "Docker"):
            Skill.objects.create(name=name)

    def make_match(self, user):
        self.client.force_login(user)
        upload = SimpleUploadedFile("cv.docx", make_docx(SAMPLE_LINES), content_type=DOCX_TYPE)
        self.client.post(reverse("resume_upload"), {"title": "My CV", "file": upload})
        resume = Resume.objects.get(user=user)
        self.client.post(
            reverse("job_create"),
            {"title": "Backend Developer", "company": "Example Co", "location": "Remote", "description": JOB_TEXT},
        )
        job = Job.objects.get(owner=user)
        self.client.post(reverse("job_match", args=[job.pk]), {"resume": resume.pk})
        return JobMatch.objects.get(resume=resume, job=job)

    def test_semantic_matching_is_off_by_default(self):
        match = self.make_match(self.alice)
        self.assertIsNone(match.semantic_similarity)
        self.assertEqual(match.details["semantic"]["status"], "disabled")
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "Semantic similarity")
        self.assertContains(response, "Not enabled")

    @override_settings(SEMANTIC_MATCHING_ENABLED=True)
    def test_semantic_score_is_saved_and_shown_separately(self):
        with patch("analyzer.semantic_matcher.compute_semantic_similarity", return_value=FAKE_SEMANTIC):
            match = self.make_match(self.alice)
        self.assertEqual(match.semantic_similarity, 61.2)
        self.assertEqual(match.skill_coverage, 75.0)
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "61.2%")
        self.assertContains(response, "Closest matching passages")

    @override_settings(SEMANTIC_MATCHING_ENABLED=True)
    def test_an_unavailable_model_does_not_break_matching(self):
        failure = SemanticUnavailable("The test model is offline.")
        with patch("analyzer.semantic_matcher.compute_semantic_similarity", side_effect=failure):
            match = self.make_match(self.alice)
        self.assertIsNone(match.semantic_similarity)
        self.assertEqual(match.details["semantic"]["status"], "unavailable")
        response = self.client.get(reverse("match_detail", args=[match.pk]))
        self.assertContains(response, "The test model is offline.")
        self.assertContains(response, "75.0%")

    def test_gap_page_shows_study_guidance_for_missing_skills(self):
        match = self.make_match(self.alice)
        response = self.client.get(reverse("match_gaps", args=[match.pk]))
        self.assertContains(response, "Docker")
        self.assertContains(response, "Project idea")
        self.assertContains(response, "What to learn")

    def test_other_users_cannot_see_gap_pages(self):
        match = self.make_match(self.alice)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("match_gaps", args=[match.pk])).status_code, 404)

    def test_gap_pages_need_login(self):
        match = self.make_match(self.alice)
        self.client.logout()
        response = self.client.get(reverse("match_gaps", args=[match.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login/"))

    def test_gap_list_shows_the_users_matches(self):
        match = self.make_match(self.alice)
        response = self.client.get(reverse("gap_list"))
        self.assertContains(response, "Backend Developer")
        self.assertContains(response, reverse("match_gaps", args=[match.pk]))