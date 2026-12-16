"""Tests for the deployment files and demo mode."""
from django.conf import settings
from django.contrib.auth.models import User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse

ROOT = settings.BASE_DIR


class DeploymentFileTests(SimpleTestCase):
    def test_build_script_uses_unix_line_endings(self):
        # A Windows line ending makes bash fail on the server with "$'\r': command not found".
        self.assertNotIn(b"\r", (ROOT / "build.sh").read_bytes())

    def test_gitattributes_keeps_shell_scripts_unix_style(self):
        text = (ROOT / ".gitattributes").read_text(encoding="utf-8")
        self.assertIn("*.sh text eol=lf", text)

    def test_core_requirements_stay_light(self):
        core = (ROOT / "requirements.txt").read_text(encoding="utf-8").lower()
        for heavy in ("sentence-transformers", "torch", "transformers"):
            self.assertNotIn(heavy, core)

    def test_semantic_requirements_are_a_separate_optional_file(self):
        text = (ROOT / "requirements-semantic.txt").read_text(encoding="utf-8").lower()
        self.assertIn("-r requirements.txt", text)
        self.assertIn("sentence-transformers", text)


class DemoBannerTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("alice", "alice@example.com", "pw-Alice-12345")

    @override_settings(DEMO_MODE=False)
    def test_demo_banner_is_hidden_by_default(self):
        self.client.force_login(self.user)
        self.assertNotContains(self.client.get(reverse("dashboard")), "Public demo")

    @override_settings(DEMO_MODE=True)
    def test_demo_banner_shows_inside_the_app(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(reverse("dashboard")), "Public demo")

    @override_settings(DEMO_MODE=True)
    def test_demo_banner_shows_on_the_register_page(self):
        self.assertContains(self.client.get(reverse("register")), "Public demo")