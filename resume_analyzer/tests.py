import io
import os
import shutil
import tempfile
import re

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

from analyzer.resume_parser import FAILED, NO_TEXT, SUCCESS, extract_text, parse_resume
from analyzer.skill_extractor import find_skills

from .models import Resume, Skill

SAMPLE_LINES = [
    "Asha Verma",
    "asha.verma@example.com | +91 98765 43210",
    "",
    "Education",
    "B.Tech in Computer Science, ABC University, 2020 - 2024",
    "",
    "Work Experience",
    "Python Developer Intern, XYZ Pvt Ltd",
    "- Built REST APIs with Django and PostgreSQL",
    "",
    "Projects",
    "Resume Analyzer using scikit-learn and spaCy",
    "",
    "Certifications",
    "AWS Cloud Practitioner",
]
DOCX_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


def make_docx(lines):
    from docx import Document

    document = Document()
    for line in lines:
        document.add_paragraph(line)
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


class ParserTests(SimpleTestCase):
    def test_phone_with_bracketed_country_code(self):
        self.assertEqual(
            parse_resume("Asha Verma\n(+91) 91234 56780")["phone"], "(+91) 91234 56780"
        )
    def test_unbalanced_bracket_in_phone_is_removed(self):
        self.assertEqual(
            parse_resume("Asha Verma\n+91) 91234 56780")["phone"], "+91 91234 56780"
        )
    def setUp(self):
        self.parsed = parse_resume("\n".join(SAMPLE_LINES))

    def test_contact_details(self):
        self.assertEqual(self.parsed["name"], "Asha Verma")
        self.assertEqual(self.parsed["email"], "asha.verma@example.com")
        self.assertEqual(re.sub(r"\D", "", self.parsed["phone"]), "919876543210")

    def test_sections(self):
        self.assertTrue(self.parsed["education"])
        self.assertIn("Python Developer Intern, XYZ Pvt Ltd", self.parsed["experience"])
        self.assertTrue(self.parsed["projects"])
        self.assertIn("AWS Cloud Practitioner", self.parsed["certifications"])

    def test_year_range_is_not_a_phone_number(self):
        self.assertIsNone(parse_resume("Education\n2019 2023 2024 2025")["phone"])

    def test_empty_docx_reports_no_text(self):
        result = extract_text(make_docx([]), "docx")
        self.assertEqual(result.status, NO_TEXT)

    def test_docx_text_is_extracted(self):
        result = extract_text(make_docx(SAMPLE_LINES), "docx")
        self.assertEqual(result.status, SUCCESS)
        self.assertIn("asha.verma@example.com", result.text)

    def test_garbage_pdf_does_not_crash(self):
        result = extract_text(b"%PDF-1.4 this is not really a pdf", "pdf")
        self.assertIn(result.status, {FAILED, NO_TEXT})


class SkillExtractorTests(SimpleTestCase):
    CATALOG = [
        {"name": "SQL", "aliases": []},
        {"name": "PostgreSQL", "aliases": ["postgres"]},
        {"name": "Java", "aliases": []},
        {"name": "JavaScript", "aliases": []},
        {"name": "C++", "aliases": []},
        {"name": "Go", "aliases": ["golang"]},
    ]

    def names(self, text):
        return {name for name, _ in find_skills(text, self.CATALOG)}

    def test_no_false_matches_inside_longer_words(self):
        found = self.names("Worked with PostgreSQL and JavaScript. Wrote C++ code.")
        self.assertEqual(found, {"PostgreSQL", "JavaScript", "C++"})

    def test_common_word_go_is_ignored_but_golang_counts(self):
        self.assertNotIn("Go", self.names("We go to market quickly."))
        self.assertIn("Go", self.names("Services written in Golang."))

    def test_mentions_are_counted(self):
        self.assertEqual(find_skills("Java, Java and more Java", self.CATALOG), [("Java", 3)])


TEST_MEDIA = tempfile.mkdtemp()


@override_settings(MEDIA_ROOT=TEST_MEDIA)
class ResumeViewTests(TestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(TEST_MEDIA, ignore_errors=True)

    def setUp(self):
        self.alice = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")
        self.bob = User.objects.create_user("bob", "bob@example.com", "pw-Bob-12345")
        Skill.objects.create(name="Django")

    def upload(self, user, name, content, content_type):
        self.client.force_login(user)
        upload = SimpleUploadedFile(name, content, content_type=content_type)
        return self.client.post(reverse("resume_upload"), {"title": "My CV", "file": upload})

    def upload_sample(self, user):
        response = self.upload(user, "cv.docx", make_docx(SAMPLE_LINES), DOCX_TYPE)
        self.assertEqual(response.status_code, 302)
        return Resume.objects.get(user=user)

    def test_docx_upload_is_parsed_and_skills_saved(self):
        resume = self.upload_sample(self.alice)
        self.assertEqual(resume.extraction_status, "success")
        self.assertEqual(resume.parsed_data["email"], "asha.verma@example.com")
        self.assertEqual([s.name for s in resume.skills.all()], ["Django"])

    def test_fake_pdf_is_rejected(self):
        response = self.upload(self.alice, "evil.pdf", b"this is not a pdf", "application/pdf")
        self.assertEqual(response.status_code, 200)  # form shown again with errors
        self.assertEqual(Resume.objects.count(), 0)

    def test_wrong_extension_is_rejected(self):
        response = self.upload(self.alice, "notes.txt", b"hello", "text/plain")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Resume.objects.count(), 0)

    def test_anonymous_users_are_sent_to_login(self):
        resume = self.upload_sample(self.alice)
        self.client.logout()
        response = self.client.get(reverse("resume_detail", args=[resume.pk]))
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.url.startswith("/login/"))

    def test_other_users_get_404(self):
        resume = self.upload_sample(self.alice)
        self.client.force_login(self.bob)
        self.assertEqual(self.client.get(reverse("resume_detail", args=[resume.pk])).status_code, 404)
        self.assertEqual(self.client.get(reverse("resume_download", args=[resume.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse("resume_delete", args=[resume.pk])).status_code, 404)
        self.assertTrue(Resume.objects.filter(pk=resume.pk).exists())

        def test_owner_can_download_as_attachment(self):
            resume = self.upload_sample(self.alice)
            response = self.client.get(reverse("resume_download", args=[resume.pk]))
            self.assertEqual(response.status_code, 200)
            self.assertIn("attachment", response["Content-Disposition"])
            # Reading the stream to the end also closes the file (the test client
            # wraps it for us). Do NOT call response.close() here: it would close
            # the shared test database connection.
            b"".join(response.streaming_content)

    def test_delete_removes_row_and_file(self):
        resume = self.upload_sample(self.alice)
        path = resume.file.path
        self.assertTrue(os.path.exists(path))
        self.client.post(reverse("resume_delete", args=[resume.pk]))
        self.assertFalse(Resume.objects.filter(pk=resume.pk).exists())
        self.assertFalse(os.path.exists(path))

    def test_owner_can_download_as_attachment(self):
        resume = self.upload_sample(self.alice)
        response = self.client.get(reverse("resume_download", args=[resume.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertIn("attachment", response["Content-Disposition"])
        # Reading the stream to the end also closes the file (the test client
        # wraps it for us). Do NOT call response.close() here: it would close
        # the shared test database connection.
        b"".join(response.streaming_content)

    def test_wrapped_lines_are_joined(self):
        text = (
            "Projects\nVoice Assistant\n"
            "Built a Python assistant that automates\ntasks and plays music.\n"
            "\u2022 Added speech recognition"
        )
        projects = parse_resume(text)["projects"]
        self.assertIn("Built a Python assistant that automates tasks and plays music.", projects)
        self.assertIn("Added speech recognition", projects)

    def test_combined_headings_are_recognized(self):
        text = (
            "Asha Verma\nExperience\nIntern at ABC\n"
            "Achievements & Certifications\nAWS Cloud Practitioner\nProjects\nTool"
        )
        parsed = parse_resume(text)
        self.assertEqual(parsed["experience"], ["Intern at ABC"])
        self.assertEqual(parsed["certifications"], ["AWS Cloud Practitioner"])