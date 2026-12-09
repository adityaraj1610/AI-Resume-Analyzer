"""Database models for the AI Resume Analyzer & Job Matcher."""
from django.conf import settings
from django.core.validators import FileExtensionValidator, MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models.functions import Lower

from .validators import resume_upload_path, validate_resume_size

User = settings.AUTH_USER_MODEL

# Every percentage in the project is stored on a 0-100 scale.
PERCENT_VALIDATORS = [MinValueValidator(0), MaxValueValidator(100)]


class Skill(models.Model):
    """A skill in the master list (e.g. Python, Docker, Machine Learning)."""

    name = models.CharField(max_length=60)
    category = models.CharField(max_length=40, blank=True)
    # Alternative spellings used when scanning text, e.g. ["postgres"] for PostgreSQL.
    aliases = models.JSONField(default=list, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["name"]
        constraints = [
            # 'Python' and 'python' count as the same skill.
            models.UniqueConstraint(Lower("name"), name="unique_skill_name_ci"),
        ]

    def __str__(self):
        return self.name


class Resume(models.Model):
    """One uploaded resume file, owned by exactly one user."""

    class ExtractionStatus(models.TextChoices):
        PENDING = "pending", "Pending"
        SUCCESS = "success", "Text extracted"
        NO_TEXT = "no_text", "No text found (possibly a scanned PDF)"
        FAILED = "failed", "Extraction failed"

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="resumes")
    title = models.CharField(max_length=150, blank=True)
    original_filename = models.CharField(max_length=255)
    file = models.FileField(
        upload_to=resume_upload_path,
        validators=[
            FileExtensionValidator(allowed_extensions=["pdf", "docx"]),
            validate_resume_size,
        ],
    )
    file_size = models.PositiveIntegerField(default=0, help_text="Size in bytes")

    extracted_text = models.TextField(blank=True)
    # Name, email, phone, education, experience, projects, certifications.
    parsed_data = models.JSONField(default=dict, blank=True)
    extraction_status = models.CharField(
        max_length=10,
        choices=ExtractionStatus.choices,
        default=ExtractionStatus.PENDING,
    )

    skills = models.ManyToManyField(
        Skill, through="ResumeSkill", related_name="resumes", blank=True
    )

    uploaded_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-uploaded_at"]
        indexes = [models.Index(fields=["user", "-uploaded_at"])]

    def __str__(self):
        return self.title or self.original_filename

    @property
    def extension(self):
        return self.original_filename.rsplit(".", 1)[-1].lower() if "." in self.original_filename else ""

    def delete(self, *args, **kwargs):
        """Delete the row, then the file on disk (resumes are private documents)."""
        storage, name = self.file.storage, self.file.name
        result = super().delete(*args, **kwargs)
        if name:
            storage.delete(name)
        return result


class ResumeSkill(models.Model):
    """Links a resume to a detected skill (the many-to-many 'through' table)."""

    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="resume_skills")
    skill = models.ForeignKey(Skill, on_delete=models.CASCADE, related_name="resume_skills")
    mentions = models.PositiveSmallIntegerField(default=1, help_text="Times the skill appears in the text")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-mentions", "skill__name"]
        constraints = [
            models.UniqueConstraint(fields=["resume", "skill"], name="unique_skill_per_resume"),
        ]

    def __str__(self):
        return f"{self.resume} - {self.skill}"


class Job(models.Model):
    """
    A job description.

    Sample jobs have is_sample=True and no owner (visible to everyone).
    Jobs a user pastes and saves have an owner and are private to them.
    """

    owner = models.ForeignKey(
        User, on_delete=models.CASCADE, null=True, blank=True, related_name="jobs"
    )
    title = models.CharField(max_length=150)
    company = models.CharField(max_length=150, blank=True)
    location = models.CharField(max_length=150, blank=True)
    description = models.TextField()
    qualifications = models.TextField(blank=True)
    experience_required = models.CharField(max_length=100, blank=True)

    required_skills = models.ManyToManyField(Skill, related_name="jobs_requiring", blank=True)
    preferred_skills = models.ManyToManyField(Skill, related_name="jobs_preferring", blank=True)

    is_sample = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["title", "company"]
        constraints = [
            # A shared sample job must never belong to one user.
            models.CheckConstraint(
                condition=models.Q(is_sample=False) | models.Q(owner__isnull=True),
                name="sample_job_has_no_owner",
            ),
        ]

    def __str__(self):
        return f"{self.title} @ {self.company}" if self.company else self.title


class JobMatch(models.Model):
    """The result of comparing one resume with one job."""

    resume = models.ForeignKey(Resume, on_delete=models.CASCADE, related_name="matches")
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="matches")

    # Two separate metrics, never merged into one number:
    text_similarity = models.FloatField(
        validators=PERCENT_VALIDATORS, help_text="TF-IDF cosine similarity, 0-100"
    )
    semantic_similarity = models.FloatField(
        validators=PERCENT_VALIDATORS,
        null=True,
        blank=True,
        help_text="Sentence Transformer similarity, 0-100 (empty if not computed)",
    )
    skill_coverage = models.FloatField(
        validators=PERCENT_VALIDATORS, help_text="Percent of required skills found, 0-100"
    )

    matched_skills = models.JSONField(default=list, blank=True)
    missing_skills = models.JSONField(default=list, blank=True)
    details = models.JSONField(default=dict, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]
        verbose_name_plural = "job matches"
        constraints = [
            models.UniqueConstraint(fields=["resume", "job"], name="unique_match_per_resume_job"),
            models.CheckConstraint(
                condition=models.Q(text_similarity__gte=0, text_similarity__lte=100),
                name="match_text_similarity_0_100",
            ),
            models.CheckConstraint(
                condition=models.Q(skill_coverage__gte=0, skill_coverage__lte=100),
                name="match_skill_coverage_0_100",
            ),
            models.CheckConstraint(
                condition=models.Q(semantic_similarity__isnull=True)
                | models.Q(semantic_similarity__gte=0, semantic_similarity__lte=100),
                name="match_semantic_similarity_0_100",
            ),
        ]

    def __str__(self):
        return f"{self.resume} vs {self.job}"


class ResumeAnalysis(models.Model):
    """
    The analysis of one resume. This is a completeness score computed by
    this project's own rules, NOT an official ATS score.
    """

    resume = models.OneToOneField(Resume, on_delete=models.CASCADE, related_name="analysis")
    completeness_score = models.FloatField(validators=PERCENT_VALIDATORS)
    skills_count = models.PositiveSmallIntegerField(default=0)

    has_education = models.BooleanField(default=False)
    has_experience = models.BooleanField(default=False)
    has_projects = models.BooleanField(default=False)
    has_certifications = models.BooleanField(default=False)

    # How the score was calculated, so the UI can explain every point.
    score_breakdown = models.JSONField(default=dict, blank=True)
    suggestions = models.JSONField(default=list, blank=True)

    analyzed_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-analyzed_at"]
        verbose_name_plural = "resume analyses"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(completeness_score__gte=0, completeness_score__lte=100),
                name="analysis_score_0_100",
            ),
        ]

    def __str__(self):
        return f"Analysis of {self.resume} ({self.completeness_score:.0f}%)"