"""Web-layer views: they handle requests and responses, not NLP logic."""
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render

from .forms import ProfileForm, RegisterForm


def home(request):
    """Send visitors to the right place depending on login status."""
    if request.user.is_authenticated:
        return redirect("dashboard")
    return redirect("login")


def register(request):
    """Create a new account and log the user in immediately."""
    if request.user.is_authenticated:
        return redirect("dashboard")

    if request.method == "POST":
        form = RegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            login(request, user)
            messages.success(request, "Welcome! Your account has been created.")
            return redirect("dashboard")
    else:
        form = RegisterForm()

    return render(request, "registration/register.html", {"form": form})


@login_required
def dashboard(request):
    """Dashboard shell. Real numbers arrive in later phases."""
    stats = [
        {"label": "Resume score", "icon": "bi-file-earmark-check", "hint": "Available after your first analysis"},
        {"label": "Skills detected", "icon": "bi-lightning-charge", "hint": "Extracted from your resume"},
        {"label": "Job match", "icon": "bi-bullseye", "hint": "Text similarity with a job"},
        {"label": "Skill coverage", "icon": "bi-pie-chart", "hint": "Required skills you already have"},
    ]
    return render(request, "resume_analyzer/dashboard.html", {"stats": stats})


@login_required
def profile(request):
    """Show and update the logged-in user's own profile only."""
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            messages.success(request, "Your profile has been updated.")
            return redirect("profile")
    else:
        form = ProfileForm(instance=request.user)

    return render(request, "resume_analyzer/profile.html", {"form": form})