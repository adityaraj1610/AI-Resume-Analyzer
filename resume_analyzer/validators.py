"""Reusable upload helpers: safe storage path and size validation."""
import os
import uuid

from django.conf import settings
from django.core.exceptions import ValidationError


def resume_upload_path(instance, filename):
    """
    Store each resume at resumes/user_<id>/<random>.<ext>.

    A random name prevents collisions and stops user-supplied names
    (like '../../x.pdf') from ever touching the file system.
    The original name is kept separately in Resume.original_filename.
    """
    extension = os.path.splitext(filename)[1].lower()
    return f"resumes/user_{instance.user_id}/{uuid.uuid4().hex}{extension}"


def validate_resume_size(file):
    """Reject files larger than MAX_UPLOAD_SIZE_MB from settings.py."""
    limit_mb = settings.MAX_UPLOAD_SIZE_MB
    if file.size > limit_mb * 1024 * 1024:
        raise ValidationError(f"File is too large. The maximum size is {limit_mb} MB.")