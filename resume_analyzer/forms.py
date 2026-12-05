"""Forms for registration, login, profile editing, and resume upload."""
from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User
from django.core.validators import FileExtensionValidator

from .models import Resume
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