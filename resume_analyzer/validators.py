"""Upload helpers: storage path, size check, and real-content check."""
import os
import re
import uuid
import zipfile

from django.conf import settings
from django.core.exceptions import ValidationError

MAX_DOCX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024  # guards against zip bombs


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


def validate_resume_content(upload):
    """
    Check what the file really is, not just what its name says.

    A PDF must contain the '%PDF-' marker near the start. A DOCX must be a ZIP
    archive containing word/document.xml.
    """
    extension = os.path.splitext(upload.name)[1].lower().lstrip(".")
    head = upload.read(1024)
    upload.seek(0)

    if extension == "pdf":
        if b"%PDF-" not in head:
            raise ValidationError("This file is not a valid PDF.")
        return

    if extension == "docx":
        if not head.startswith(b"PK\x03\x04"):
            raise ValidationError("This file is not a valid DOCX document.")
        try:
            with zipfile.ZipFile(upload) as archive:
                names = archive.namelist()
                total_size = sum(item.file_size for item in archive.infolist())
        except zipfile.BadZipFile:
            raise ValidationError("This file is not a valid DOCX document.")
        finally:
            upload.seek(0)
        if "word/document.xml" not in names:
            raise ValidationError("This file is not a valid DOCX document.")
        if total_size > MAX_DOCX_UNCOMPRESSED_BYTES:
            raise ValidationError("This document is too large once unpacked.")


def clean_original_filename(name):
    """Keep only a safe display name: no folders, no control characters, max 255 chars."""
    name = os.path.basename(name.replace("\\", "/"))
    name = re.sub(r"[\x00-\x1f\x7f]", "", name).strip()
    if len(name) > 255:
        stem, extension = os.path.splitext(name)
        name = stem[: 255 - len(extension)] + extension
    return name or "resume"