"""Tests for the bullet improver, interview questions and career roadmap."""
import io
import json
import re
import shutil
import tempfile

from django.conf import settings
from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.improver import analyze_bullets
from analyzer.interview import build_interview_questions, role_family
from analyzer.roadmap import PREREQUISITES, build_roadmap

from .models import Job, Resume
from .services import analyze_job
from .tests import DOCX_TYPE, SAMPLE_LINES, make_docx


def analyze(*lines, catalog=None, section="experience"):
    return analyze_bullets({section: list(lines)}, catalog)


class ImproverTests(SimpleTestCase):
    def test_a_weak_opening_gets_verb_swaps_that_keep_the_users_words(self):
        bullet = analyze("Worked on the billing module using Django")["bullets"][0]
        texts = [rewrite["text"] for rewrite in bullet["rewrites"]]
        self.assertIn("Built the billing module using Django", texts)
        self.assertTrue(all(text.endswith("the billing module using Django") for text in texts))
        self.assertEqual(bullet["status"], "improve")

    def test_rewrites_never_add_numbers_or_new_words(self):
        samples = {
            "Worked on the report generator for 12 teams": "the report generator for 12 teams",
            "Helped with testing the login form": "testing the login form",
            "Handled customer queries": "customer queries",
            "Involved in building a small API": "building a small API",
        }
        for original, remainder in samples.items():
            with self.subTest(original=original):
                bullet = analyze(original)["bullets"][0]
                self.assertTrue(bullet["rewrites"])
                for rewrite in bullet["rewrites"]:
                    self.assertTrue(rewrite["text"].endswith(remainder))
                    self.assertEqual(
                        re.findall(r"\d+", rewrite["text"]), re.findall(r"\d+", original)
                    )

    def test_responsible_for_with_a_gerund_gets_advice_but_no_automatic_rewrite(self):
        bullet = analyze("Responsible for testing the payment API")["bullets"][0]
        self.assertEqual(bullet["rewrites"], [])
        self.assertIn("weak_opening", [note["kind"] for note in bullet["notes"]])

    def test_first_person_is_removed_without_changing_the_rest(self):
        bullet = analyze("I built a login page using Flask")["bullets"][0]
        self.assertIn("Built a login page using Flask", [r["text"] for r in bullet["rewrites"]])
        self.assertIn("first_person", [note["kind"] for note in bullet["notes"]])

    def test_a_strong_bullet_with_a_real_figure_looks_good(self):
        bullet = analyze("Reduced page load time by 30% using caching")["bullets"][0]
        self.assertEqual(bullet["status"], "good")
        self.assertEqual(bullet["notes"], [])

    def test_a_strong_bullet_without_a_figure_only_gets_an_optional_idea(self):
        text = "Developed a voice assistant that recognizes spoken commands and opens websites"
        bullet = analyze(text)["bullets"][0]
        self.assertEqual(bullet["status"], "optional")
        self.assertEqual([note["kind"] for note in bullet["notes"]], ["metric"])

    def test_titles_tech_lists_and_dates_are_skipped(self):
        result = analyze(
            "NOVA - Voice Activated Virtual Assistant",
            "Python, SpeechRecognition, pyttsx3",
            "April 2026",
            section="projects",
        )
        self.assertEqual(result["bullets"], [])
        self.assertEqual(result["summary"]["skipped"], 3)

    def test_repeated_opening_verbs_are_reported(self):
        result = analyze(
            "Developed a parser for resumes in Python",
            "Developed a small web page for results",
            "Developed tests for the parser module",
        )
        self.assertEqual(result["summary"]["repeated_verbs"], [{"verb": "Developed", "count": 3}])

    def test_very_long_bullets_are_flagged(self):
        line = ("Developed " + "a very detailed feature " * 10).strip()
        bullet = analyze(line)["bullets"][0]
        self.assertIn("length", [note["kind"] for note in bullet["notes"]])

    def test_a_missing_tool_is_an_optional_idea_only_when_a_catalog_is_given(self):
        catalog = [{"name": "Python", "aliases": []}]
        plain = analyze("Developed a feature that lets managers review weekly reports", catalog=catalog)
        named = analyze("Developed a feature in Python that lets managers review weekly reports", catalog=catalog)
        self.assertIn("tool", [n["kind"] for n in plain["bullets"][0]["notes"]])
        self.assertNotIn("tool", [n["kind"] for n in named["bullets"][0]["notes"]])


class InterviewTests(SimpleTestCase):
    def build(self, **kwargs):
        options = {"resume_skills": ["Python", "Django"]}
        options.update(kwargs)
        return build_interview_questions(**options)

    def test_skill_questions_only_mention_skills_from_the_resume_or_job(self):
        questions = self.build(
            job_title="Backend Developer", required=["Python", "Docker"], missing_required=["Docker"]
        )
        mentioned = {q["skill"] for q in questions if q["skill"]}
        self.assertTrue(mentioned <= {"Python", "Django", "Docker"})

    def test_the_users_own_bullets_are_quoted_back(self):
        bullet = "Built a login page using Flask"
        questions = self.build(bullets=[bullet])
        self.assertTrue(
            any(q["category"] == "Your projects and experience" and bullet in q["question"] for q in questions)
        )

    def test_a_missing_required_skill_gets_an_honest_gap_question(self):
        questions = self.build(
            job_title="Backend Developer", required=["Python", "Docker"], missing_required=["Docker"]
        )
        self.assertTrue(
            any(q["skill"] == "Docker" and "not on your resume" in q["question"] for q in questions)
        )

    def test_the_role_family_comes_from_the_job_title(self):
        cases = {
            "Junior Data Analyst": "data",
            "Machine Learning Engineer": "ml",
            "Backend Developer": "backend",
            "Python Developer": "backend",
            "Software Engineer": "general",
        }
        for title, family in cases.items():
            with self.subTest(title=title):
                self.assertEqual(role_family(title), family)

    def test_the_question_list_is_capped_and_has_no_duplicates(self):
        skills = ["Python", "Java", "SQL", "Django", "REST API", "PostgreSQL",
                  "Git", "Docker", "JavaScript", "Pandas", "Linux", "AWS"]
        questions = self.build(
            resume_skills=skills,
            bullets=["Built A", "Built B", "Built C", "Built D", "Built E", "Built F"],
            job_title="Data Analyst",
        )
        texts = [q["question"] for q in questions]
        self.assertEqual(len(texts), len(set(texts)))
        self.assertLessEqual(len(texts), 25)

    def test_without_a_job_there_are_no_gap_or_role_questions(self):
        categories = {q["category"] for q in self.build()}
        self.assertNotIn("Gaps for this role", categories)
        self.assertNotIn("About the role", categories)


EMPTY_GUIDES = {"skills": {}, "categories": {}}


def steps_of(roadmap):
    return [step for phase in roadmap["phases"] for step in phase["steps"]]


class RoadmapTests(SimpleTestCase):
    def test_the_most_required_skill_comes_first(self):
        roadmap = build_roadmap({"AWS": 2, "Docker": 5}, 6, [], {}, EMPTY_GUIDES, {})
        self.assertEqual([step["skill"] for step in steps_of(roadmap)], ["Docker", "AWS"])

    def test_missing_foundations_are_inserted_first_and_only_when_needed(self):
        prerequisites = {"Kubernetes": ["Docker"]}
        without = steps_of(build_roadmap({"Kubernetes": 3}, 4, [], {}, EMPTY_GUIDES, prerequisites))
        self.assertEqual([step["skill"] for step in without], ["Docker", "Kubernetes"])
        self.assertEqual(without[0]["kind"], "prerequisite")
        self.assertEqual(without[0]["unlocks"], ["Kubernetes"])

        with_docker = steps_of(
            build_roadmap({"Kubernetes": 3}, 4, ["Docker"], {}, EMPTY_GUIDES, prerequisites)
        )
        self.assertEqual([step["skill"] for step in with_docker], ["Kubernetes"])
        self.assertEqual(with_docker[0]["prerequisites"], [{"name": "Docker", "status": "have"}])

    def test_skills_you_already_have_are_never_in_the_roadmap(self):
        roadmap = build_roadmap({"Python": 4, "Docker": 1}, 5, ["python"], {}, EMPTY_GUIDES, {})
        self.assertEqual([step["skill"] for step in steps_of(roadmap)], ["Docker"])

    def test_steps_are_grouped_into_phases_of_three(self):
        demand = {name: count for name, count in zip("ABCDEFG", range(7, 0, -1))}
        roadmap = build_roadmap(demand, 7, [], {}, EMPTY_GUIDES, {})
        self.assertEqual([len(phase["steps"]) for phase in roadmap["phases"]], [3, 3, 1])
        self.assertEqual([phase["name"] for phase in roadmap["phases"]], ["Start here", "Next", "Later"])

    def test_no_demand_gives_an_empty_roadmap(self):
        roadmap = build_roadmap({}, 5, [], {}, EMPTY_GUIDES, {})
        self.assertEqual(roadmap["phases"], [])
        self.assertEqual(roadmap["steps_count"], 0)

    def test_prerequisite_data_matches_the_skill_list_and_has_no_loops(self):
        path = settings.BASE_DIR / "analyzer" / "data" / "skills.json"
        catalog = json.loads(path.read_text(encoding="utf-8"))
        names = {skill for group in catalog.values() for skill in group}
        for skill, needed in PREREQUISITES.items():
            self.assertIn(skill, names)
            for other in needed:
                self.assertIn(other, names)

        def depth(skill, seen=()):
            self.assertNotIn(skill, seen, f"loop at {skill}")
            return 1 + max((depth(p, seen + (skill,)) for p in PREREQUISITES.get(skill, [])), default=0)

        for skill in PREREQUISITES:
            depth(skill)


TEST_MEDIA = tempfile.mkdtemp()


def quiet(command):
    call_command(command, stdout=io.StringIO())


@override_settings(MEDIA_ROOT=TEST_MEDIA, SEMANTIC_MATCHING_ENABLED=False)
class AdvancedViewTests(TestCase):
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

    def test_improve_page_explains_that_it_only_rewords(self):
        resume = self.make_resume(self.alice)
        response = self.client.get(reverse("resume_improve", args=[resume.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "only reword what you already wrote")

    def test_resume_tools_are_private(self):
        resume = self.make_resume(self.alice)
        self.client.force_login(self.bob)
        for name in ("resume_improve", "resume_interview"):
            self.assertEqual(self.client.get(reverse(name, args=[resume.pk])).status_code, 404)

    def test_tools_need_login(self):
        resume = self.make_resume(self.alice)
        self.client.logout()
        urls = [
            reverse("resume_improve", args=[resume.pk]),
            reverse("resume_interview", args=[resume.pk]),
            reverse("roadmap"),
        ]
        for url in urls:
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)
            self.assertTrue(response.url.startswith("/login/"))

    def test_interview_page_adds_gap_questions_for_a_job(self):
        resume = self.make_resume(self.alice)
        job = Job.objects.get(is_sample=True, title="Backend Developer")
        response = self.client.get(reverse("resume_interview", args=[resume.pk]), {"job": job.pk})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "not on your resume")

    def test_interview_ignores_another_users_private_job(self):
        private = Job.objects.create(
            owner=self.alice,
            title="Secret Role",
            description="Requirements\n- Kubernetes and Docker experience needed here",
        )
        bobs_resume = self.make_resume(self.bob)
        response = self.client.get(reverse("resume_interview", args=[bobs_resume.pk]), {"job": private.pk})
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Secret Role")

    def test_roadmap_builds_steps_from_the_sample_jobs(self):
        self.make_resume(self.alice)
        response = self.client.get(reverse("roadmap"))
        self.assertEqual(response.status_code, 200)
        self.assertGreater(response.context["roadmap"]["steps_count"], 0)
        self.assertContains(response, "sample job descriptions")

    def test_roadmap_title_filter_limits_the_jobs_compared(self):
        self.make_resume(self.alice)
        everything = self.client.get(reverse("roadmap")).context["roadmap"]["total_jobs"]
        analysts = self.client.get(reverse("roadmap"), {"q": "analyst"}).context["roadmap"]["total_jobs"]
        self.assertEqual(analysts, 2)
        self.assertGreater(everything, analysts)

    def test_roadmap_never_counts_other_users_private_jobs(self):
        self.make_resume(self.alice)
        before = self.client.get(reverse("roadmap")).context["roadmap"]["total_jobs"]
        private = Job.objects.create(
            owner=self.bob,
            title="Bobs Secret",
            description="Requirements\n- Kubernetes and Docker and Linux needed here",
        )
        analyze_job(private)
        after = self.client.get(reverse("roadmap")).context["roadmap"]["total_jobs"]
        self.assertEqual(before, after)

    def test_resume_page_links_to_the_new_tools(self):
        resume = self.make_resume(self.alice)
        response = self.client.get(reverse("resume_detail", args=[resume.pk]))
        self.assertContains(response, "Improve bullets")
        self.assertContains(response, "Interview questions")

    def test_all_remaining_steps_share_the_last_phase(self):
        demand = {name: count for name, count in zip("ABCDEFGHIJ", range(10, 0, -1))}
        roadmap = build_roadmap(demand, 10, [], {}, EMPTY_GUIDES, {})
        self.assertEqual([len(p["steps"]) for p in roadmap["phases"]], [3, 3, 4])
        self.assertEqual([p["name"] for p in roadmap["phases"]], ["Start here", "Next", "Later"])