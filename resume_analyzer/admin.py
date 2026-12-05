from django.contrib import admin

from .models import Job, JobMatch, Resume, ResumeAnalysis, ResumeSkill, Skill


@admin.register(Skill)
class SkillAdmin(admin.ModelAdmin):
    list_display = ("name", "category")
    list_filter = ("category",)
    search_fields = ("name",)  # also required for autocomplete in other admins


class ResumeSkillInline(admin.TabularInline):
    model = ResumeSkill
    extra = 0
    autocomplete_fields = ("skill",)


@admin.register(Resume)
class ResumeAdmin(admin.ModelAdmin):
    list_display = ("__str__", "user", "extraction_status", "file_size", "uploaded_at")
    list_filter = ("extraction_status", "uploaded_at")
    search_fields = ("title", "original_filename", "user__username")
    readonly_fields = ("uploaded_at", "updated_at")
    inlines = [ResumeSkillInline]


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "is_sample", "owner", "created_at")
    list_filter = ("is_sample",)
    search_fields = ("title", "company")
    autocomplete_fields = ("required_skills", "preferred_skills")


@admin.register(JobMatch)
class JobMatchAdmin(admin.ModelAdmin):
    list_display = ("resume", "job", "text_similarity", "semantic_similarity", "skill_coverage", "updated_at")
    list_filter = ("updated_at",)


@admin.register(ResumeAnalysis)
class ResumeAnalysisAdmin(admin.ModelAdmin):
    list_display = ("resume", "completeness_score", "skills_count", "analyzed_at")