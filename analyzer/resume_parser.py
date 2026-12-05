"""
Resume text extraction and parsing.

Pure Python: no Django imports. Text goes in, plain data comes out.
Everything here is rule-based (regular expressions and heading matching),
so results are good but not perfect, and the UI says so.
"""
import io
import re
from dataclasses import dataclass

# Status values match Resume.ExtractionStatus in models.py.
SUCCESS = "success"
NO_TEXT = "no_text"
FAILED = "failed"

MAX_PDF_PAGES = 20      # resumes are short; this caps the work done per file
MIN_TEXT_CHARS = 50     # fewer non-space characters than this = probably a scan


class ExtractionError(Exception):
    """Raised with a user-friendly message when a file cannot be read."""


@dataclass
class ExtractionResult:
    status: str
    text: str = ""
    message: str = ""
    page_count: int = 0


# ---------------------------------------------------------------------
# Step 1: get raw text out of the file
# ---------------------------------------------------------------------
def _read_pdf(data):
    import pymupdf  # imported here so the rest of the module works without it

    try:
        doc = pymupdf.open(stream=data, filetype="pdf")
    except Exception:
        raise ExtractionError("This PDF could not be opened. It may be corrupted.")

    try:
        if getattr(doc, "needs_pass", False):
            raise ExtractionError(
                "This PDF is password-protected. Remove the password and upload it again."
            )
        total_pages = len(doc)
        pages = min(total_pages, MAX_PDF_PAGES)
        text = "\n".join(doc[index].get_text() for index in range(pages))
        return text, total_pages
    finally:
        doc.close()


def _iter_docx_blocks(document):
    """Yield paragraphs and tables in the order they appear in the document."""
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    for child in document.element.body.iterchildren():
        tag = child.tag.rsplit("}", 1)[-1]
        if tag == "p":
            yield Paragraph(child, document)
        elif tag == "tbl":
            yield Table(child, document)


def _read_docx(data):
    from docx import Document

    document = Document(io.BytesIO(data))
    lines = []
    for block in _iter_docx_blocks(document):
        if hasattr(block, "rows"):  # a table (many resume templates use them)
            for row in block.rows:
                cells = []
                for cell in row.cells:
                    value = cell.text.strip()
                    # merged cells repeat the same text; keep it once
                    if value and (not cells or cells[-1] != value):
                        cells.append(value)
                if cells:
                    lines.append(" | ".join(cells))
        else:
            lines.append(block.text)
    return "\n".join(lines), 0


def clean_text(text):
    """Normalize whitespace and remove characters that cause trouble later."""
    text = text.replace("\x00", "")  # PostgreSQL cannot store NUL characters
    text = re.sub(r"[\x01-\x08\x0b\x0c\x0e-\x1f]", "", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def extract_text(data, extension):
    """
    Read text from PDF or DOCX bytes.

    Never raises: always returns an ExtractionResult whose status is
    "success", "no_text" (e.g. a scanned PDF), or "failed".
    """
    extension = extension.lower().lstrip(".")
    try:
        if extension == "pdf":
            raw, pages = _read_pdf(data)
        elif extension == "docx":
            raw, pages = _read_docx(data)
        else:
            return ExtractionResult(FAILED, message=f"Unsupported file type: .{extension}")
    except ExtractionError as exc:
        return ExtractionResult(FAILED, message=str(exc))
    except Exception:
        # Deliberately generic: never show internal error details to users.
        return ExtractionResult(FAILED, message="The file could not be read. It may be corrupted.")

    text = clean_text(raw)

    # Scanned-PDF detection: a page image has no selectable text.
    if len(re.sub(r"\s", "", text)) < MIN_TEXT_CHARS:
        if extension == "pdf":
            message = (
                "No selectable text was found. This PDF is probably a scan or an image. "
                "Export a text-based PDF from your editor, or upload a DOCX version."
            )
        else:
            message = "No readable text was found in this document."
        return ExtractionResult(NO_TEXT, message=message, page_count=pages)

    return ExtractionResult(SUCCESS, text=text, page_count=pages)


# ---------------------------------------------------------------------
# Step 2: find structure in the text
# ---------------------------------------------------------------------
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\w/])\(?\+?\d[\d\s().\-]{8,18}\d(?![\w/])")
YEAR_RANGE_RE = re.compile(r"^(?:(?:19|20)\d{2}[\s\-\u2013]*){2,}$")
BULLET_RE = re.compile(r"^[\u2022\u25cf\u25aa\u25a0\u25e6\u2023\u00b7\-\u2013\u2014*]+\s*")

_SECTION_ALIASES = {
    "summary": {
        "summary", "professional summary", "career summary", "profile",
        "professional profile", "objective", "career objective", "about me", "about",
    },
    "education": {
        "education", "academic background", "academic qualification",
        "academic qualifications", "educational qualifications",
        "education and qualifications", "education and training", "academics",
    },
    "experience": {
        "experience", "work experience", "professional experience",
        "employment history", "work history", "internship", "internships",
        "internship experience", "industrial training",
    },
    "projects": {
        "projects", "academic projects", "personal projects", "key projects",
        "project work", "selected projects", "project experience",
    },
    "certifications": {
        "certifications", "certification", "certificates",
        "licenses and certifications", "courses and certifications", "courses",
        "training and certifications", "online courses",
    },
    "skills": {
        "skills", "technical skills", "key skills", "core skills",
        "core competencies", "technologies", "tech stack", "skills and tools",
        "technical proficiency",
    },
    # Headings we do not store, but which must END the previous section.
    "other": {
        "achievements", "awards", "awards and achievements", "honors and awards",
        "hobbies", "interests", "hobbies and interests", "languages", "references",
        "declaration", "extracurricular activities", "extracurriculars",
        "publications", "volunteering", "volunteer experience", "personal details",
        "personal information", "contact", "contact information",
    },
    
}
_SECTION_ALIASES["experience"] |= {
    "experience and internships", "internships and training", "training and internships",
    "internship and training", "relevant experience", "work and internship experience",
    "employment", "career history", "professional training", "training",
}
_SECTION_ALIASES["certifications"] |= {
    "achievements and certifications", "certifications and achievements",
    "certificates and achievements", "certifications and courses",
    "professional certifications", "technical certifications", "licenses",
    "licences and certifications", "certified courses", "courses and training",
}
_SECTION_ALIASES["skills"] |= {
    "programming languages", "tools and technologies", "languages and tools",
    "technical skills and tools",
}
_SECTION_ALIASES["other"] |= {
    "positions of responsibility", "leadership", "leadership and activities",
    "co curricular activities", "extra curricular activities", "scholarships",
    "languages known", "areas of interest", "strengths",
}
_HEADING_LOOKUP = {
    alias: section for section, aliases in _SECTION_ALIASES.items() for alias in aliases
}
_STORED_SECTIONS = ("summary", "education", "experience", "projects", "certifications")
_NAME_STOPWORDS = {"resume", "curriculum", "vitae", "cv", "profile", "contact"}
MAX_LINES_PER_SECTION = 80


def _normalize_heading(line):
    """'Technical Skills:' -> 'technical skills'. Returns '' for long lines."""
    line = line.strip().strip(":").strip()
    if not line or len(line) > 40:
        return ""
    line = line.replace("&", " and ")
    line = re.sub(r"[^A-Za-z ]", " ", line)
    return re.sub(r"\s+", " ", line).strip().lower()


def split_sections(text):
    """Return (header_lines, {section_name: [lines]}). Header = lines before any heading."""
    sections = {name: [] for name in _SECTION_ALIASES}
    header = []
    current = None
    pending_bullet = False  # PDFs often put the bullet symbol on a line of its own
    for raw_line in text.split("\n"):
        line = raw_line.strip()
        if not line:
            continue
        section = _HEADING_LOOKUP.get(_normalize_heading(line))
        if section:
            current = section
            pending_bullet = False
            continue

        stripped = BULLET_RE.sub("", line)
        had_bullet = stripped != line
        if not stripped:
            pending_bullet = pending_bullet or had_bullet
            continue
        is_new_item = had_bullet or pending_bullet
        pending_bullet = False

        if current is None:
            header.append(stripped)
            continue
        lines = sections[current]
        # A lowercase start with no bullet means the sentence wrapped from the line above.
        if lines and not is_new_item and stripped[0].islower():
            lines[-1] += " " + stripped
        else:
            lines.append(stripped)
    return header, sections

def _find_email(text):
    match = EMAIL_RE.search(text)
    return match.group(0).lower() if match else None


def _tidy_phone(candidate):
    """'+91) 91234 56780' -> '+91 91234 56780': drop brackets that have no partner."""
    if candidate.count("(") != candidate.count(")"):
        candidate = candidate.replace("(", "").replace(")", "")
    return re.sub(r"\s+", " ", candidate).strip()


def _find_phone(text):
    for match in PHONE_RE.finditer(text):
        candidate = match.group(0).strip()
        digits = re.sub(r"\D", "", candidate)
        if not 10 <= len(digits) <= 13:
            continue
        if YEAR_RANGE_RE.match(candidate):  # e.g. "2019 2023 2024" is not a phone
            continue
        return _tidy_phone(candidate)
    return None
def _find_name(lines):
    """Guess the candidate's name: first short, letters-only line near the top."""
    for line in lines[:8]:
        candidate = line.strip()
        if "@" in candidate or "http" in candidate.lower() or re.search(r"\d", candidate):
            continue
        words = candidate.split()
        if not 2 <= len(words) <= 4:
            continue
        if any(word.lower().strip(".,") in _NAME_STOPWORDS for word in words):
            continue
        if not all(re.fullmatch(r"[A-Za-z][A-Za-z.'\-]*", word) for word in words):
            continue
        return candidate.title() if candidate.isupper() else candidate
    return None


def parse_resume(text):
    """Turn clean resume text into a dictionary of structured details."""
    header, sections = split_sections(text)
    parsed = {
        "name": _find_name(header or text.split("\n")[:8]),
        "email": _find_email(text),
        "phone": _find_phone(text),
    }
    for name in _STORED_SECTIONS:
        parsed[name] = sections[name][:MAX_LINES_PER_SECTION]
    return parsed