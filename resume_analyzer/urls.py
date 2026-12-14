from django.contrib.auth import views as auth_views
from django.urls import path

from . import gap_views, job_views, views , recommendation_views , advanced_views
from .forms import LoginForm

urlpatterns = [
    path("", views.home, name="home"),
    path("register/", views.register, name="register"),
    path(
        "login/",
        auth_views.LoginView.as_view(
            authentication_form=LoginForm,
            redirect_authenticated_user=True,
        ),
        name="login",
    ),
    path("logout/", auth_views.LogoutView.as_view(), name="logout"),
    path("dashboard/", views.dashboard, name="dashboard"),
    path("profile/", views.profile, name="profile"),
    # Resumes
    path("resumes/", views.resume_list, name="resume_list"),
    path("resumes/upload/", views.resume_upload, name="resume_upload"),
    path("resumes/<int:pk>/", views.resume_detail, name="resume_detail"),
    path("resumes/<int:pk>/reanalyze/", views.resume_reanalyze, name="resume_reanalyze"),
    path("resumes/<int:pk>/download/", views.resume_download, name="resume_download"),
    path("resumes/<int:pk>/delete/", views.resume_delete, name="resume_delete"),
    # Jobs and matches
    path("jobs/", job_views.job_list, name="job_list"),
    path("jobs/new/", job_views.job_create, name="job_create"),
    path("jobs/<int:pk>/", job_views.job_detail, name="job_detail"),
    path("jobs/<int:pk>/edit/", job_views.job_edit, name="job_edit"),
    path("jobs/<int:pk>/reanalyze/", job_views.job_reanalyze, name="job_reanalyze"),
    path("jobs/<int:pk>/delete/", job_views.job_delete, name="job_delete"),
    path("jobs/<int:pk>/match/", job_views.job_match, name="job_match"),
    path("matches/<int:pk>/", job_views.match_detail, name="match_detail"),
    # Skill gaps
    path("gaps/", gap_views.gap_list, name="gap_list"),
    path("matches/<int:pk>/gaps/", gap_views.match_gaps, name="match_gaps"),
    # Recommendations
    path("recommendations/", recommendation_views.recommendations, name="recommendations"),
    # Advanced features
    path("resumes/<int:pk>/improve/", advanced_views.resume_improve, name="resume_improve"),
    path("resumes/<int:pk>/interview/", advanced_views.resume_interview, name="resume_interview"),
    path("roadmap/", advanced_views.roadmap, name="roadmap"),
]