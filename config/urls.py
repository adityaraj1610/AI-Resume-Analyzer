from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("resume_analyzer.urls")),
]

# Note: there is intentionally NO route for /media/. Resumes are private, so
# they are served only by the login-checked download view in resume_analyzer.