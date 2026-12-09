"""Forms for registration, login, profile editing, and resume upload."""
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator

from .models import Job , Resume
from .validators import validate_resume_content, validate_resume_size


class BootstrapFormMixin:
    """Adds Bootstrap's 'form-control' class to every field widget."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault("class", "form-control")


class LoginForm(BootstrapFormMixin, AuthenticationForm):
    """Django's login form with Bootstrap styling and friendlier placeholders."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs["placeholder"] = "Username"
        self.fields["password"].widget.attrs["placeholder"] = "Password"


class RegisterForm(BootstrapFormMixin, UserCreationForm):
    """Registration with a required, unique email address."""

    email = forms.EmailField(required=True)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email already exists.")
        return email


class ProfileForm(BootstrapFormMixin, forms.ModelForm):
    """Lets a logged-in user edit their name and email."""

    email = forms.EmailField(required=True)

    class Meta:
        model = User
        fields = ("first_name", "last_name", "email")

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        taken = User.objects.filter(email__iexact=email).exclude(pk=self.instance.pk)
        if taken.exists():
            raise forms.ValidationError("This email is used by another account.")
        return email


class ResumeUploadForm(BootstrapFormMixin, forms.ModelForm):
    """Upload form. Checks run cheapest first: size, extension, then real content."""

    class Meta:
        model = Resume
        fields = ("title", "file")
        labels = {"title": "Title (optional)", "file": "Resume file"}
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Backend developer resume"}),
            "file": forms.FileInput(attrs={"accept": ".pdf,.docx"}),
        }

    def clean_file(self):
        upload = self.cleaned_data["file"]
        validate_resume_size(upload)
        FileExtensionValidator(allowed_extensions=["pdf", "docx"])(upload)
        validate_resume_content(upload)
        return upload


class JobForm(BootstrapFormMixin, forms.ModelForm):
    """Paste a job description. Skills are extracted after saving."""

    class Meta:
        model = Job
        fields = ("title", "company", "location", "description")
        labels = {
            "title": "Job title",
            "company": "Company (optional)",
            "location": "Location (optional)",
            "description": "Job description",
        }
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "e.g. Python Developer"}),
            "company": forms.TextInput(attrs={"placeholder": "e.g. Example Technologies"}),
            "location": forms.TextInput(attrs={"placeholder": "e.g. Remote"}),
            "description": forms.Textarea(
                attrs={"rows": 14, "placeholder": "Paste the full job description here..."}
            ),
        }

    def clean_title(self):
        return self.cleaned_data["title"].strip()

    def clean_description(self):
        text = self.cleaned_data["description"].replace("\x00", "").strip()
        if len(text) < 50:
            raise forms.ValidationError("Paste the full job description (at least 50 characters).")
        if len(text) > 20000:
            raise forms.ValidationError("This description is too long. The limit is 20,000 characters.")
        return text


class MatchForm(forms.Form):
    """Choose which of the user's own analyzed resumes to compare with a job."""

    resume = forms.ModelChoiceField(
        queryset=Resume.objects.none(),
        empty_label="Choose a resume",
        label="Resume",
        widget=forms.Select(attrs={"class": "form-select"}),
    )

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Only this user's resumes whose text was read. Another user's resume
        # ID simply fails validation as an invalid choice.
        self.fields["resume"].queryset = Resume.objects.filter(
            user=user, extraction_status=Resume.ExtractionStatus.SUCCESS
        )