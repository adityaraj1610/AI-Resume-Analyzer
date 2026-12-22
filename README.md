# AI Resume Analyzer & Job Matcher

Upload a resume, see how complete it is, compare it with job descriptions, find the skills you are missing, and get a study plan. Built with Django and PostgreSQL, using rule-based NLP and classic machine learning (TF-IDF and cosine similarity), with optional semantic matching.

![Python](https://img.shields.io/badge/python-3.12%2B-blue)
![Django](https://img.shields.io/badge/django-6.1-0c4b33)
![PostgreSQL](https://img.shields.io/badge/postgresql-15%2B-336791)
![License](https://img.shields.io/badge/license-AGPL--3.0-lightgrey)

> **Honest framing.** The resume score is this project's own rubric, **not an ATS score**. The 12 sample jobs are **fictional**, and the app does **not** fetch real vacancies. Nothing here predicts whether an employer would shortlist you.

## Screenshots

<table>
  <tr>
    <td><img src="docs/screenshots/01-dashboard.png" alt="Dashboard"><br><sub>Dashboard with score, skills and top roles</sub></td>
    <td><img src="docs/screenshots/02-resume-analysis.png" alt="Resume score breakdown"><br><sub>Score breakdown, explained point by point</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/03-job-match.png" alt="Job match"><br><sub>Match result: separate similarity and coverage numbers</sub></td>
    <td><img src="docs/screenshots/04-skill-gap.png" alt="Skill gap analysis"><br><sub>Skill gaps with study topics and project ideas</sub></td>
    <td><img src="docs/screenshots/05-recommendations.png" alt="Recommendations"><br><sub>Ranked recommendations with filters</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/06-improve-bullets.png" alt="Bullet improvement"><br><sub>Bullet-point suggestions that never add facts</sub></td>
    <td><img src="docs/screenshots/07-interview-questions.png" alt="Interview questions"><br><sub>Practice questions from your own resume</sub></td>
    <td><img src="docs/screenshots/08-career-roadmap.png" alt="Career roadmap"><br><sub>Study roadmap from the skills jobs want</sub></td>
  </tr>
</table>

## Features

**Accounts and privacy**
- Registration, login, logout, and a profile page, with Django's password hashing and validators
- Every resume and saved job is private to its owner. Anyone else gets a 404.

**Resume upload and parsing**
- PDF and DOCX uploads, checked for extension, size (5 MB), and real file content
- Extracts name, email, phone, education, experience, projects, and certifications
- Detects scanned or image-only PDFs and explains why they cannot be read

**Resume analyzer**
- Completeness score out of 100 with every point explained (see [How the score works](#how-the-score-works))
- Technical skills matched against a catalog of roughly 100 skills with aliases
- Improvement suggestions, ordered by the points they could earn

**Job descriptions and matching**
- Paste a job description and extract required skills, preferred skills, qualifications, and the experience wanted
- Compare it with a resume using **TF-IDF with cosine similarity** (text similarity) and **skill coverage**, kept as separate numbers
- Optional **semantic similarity** with Sentence Transformers
- Shows matched skills, missing skills, and which resume sections are most relevant

**Skill gaps, recommendations and planning**
- Skill gap analysis: why each missing skill may matter, what to learn, and a project idea
- 12 fictional sample jobs (Python, Java, Backend, Data Analyst, Machine Learning, and Software Engineer roles), ranked against your resume with filters for job title and required skills
- Career roadmap: an ordered study plan from the skills that jobs require and you lack, with prerequisites first

**Writing and interview help (rule-based, no external AI service)**
- Bullet-point review that rewords weak openings and **never adds numbers, tools, results, or skills**
- Interview questions built from your own skills, your own bullets, and the job you pick

**Dashboard**
- Resume score, skills detected, job match, skill coverage, a Chart.js score breakdown, recent analyses, and top recommended roles

## How it works

```
Browser (Bootstrap 5, Chart.js)
        |
        v
Django views ----------------> resume_analyzer/services.py ----> PostgreSQL
(auth, forms, permissions)     (the only bridge between          (Django ORM,
                                web code and analysis code)       constraints)
                                        |
                                        v
                          analyzer/  (pure Python, no Django imports)
          parser | skills | scoring | job parser | matcher | gaps | recommender | ...
```

The `analyzer/` package takes plain text in and returns plain data out. It knows nothing about requests or databases, which keeps it easy to test and to reuse.

**Data flow for an upload:** the form validates the file, the file is stored under a random name, `analyzer/resume_parser.py` extracts the text, `skill_extractor.py` finds skills, `resume_scoring.py` scores it, and the results are saved to the database.

### How the score works

The completeness score is the plain sum of nine checks. The weights are my own design choices, kept as constants in [`analyzer/resume_scoring.py`](analyzer/resume_scoring.py). The page shows what was checked and the points earned for every row.

| Check | Points | Rule |
|---|---|---|
| Contact details | 15 | Name 4, email 4, phone 4, LinkedIn or GitHub link 3 |
| Summary | 5 | A Summary, Profile, or Objective section exists |
| Technical skills | 20 | 2 points per detected skill, up to 10 skills |
| Education | 15 | An Education section exists |
| Experience | 15 | An Experience or Internship section exists |
| Projects | 15 | A Projects section exists |
| Certifications | 5 | A Certifications or Courses section exists |
| Length | 5 | 150 to 900 words is full marks, and somewhat shorter or longer earns 2 |
| Measurable results | 5 | 3 or more lines with a percentage or a number with a unit earns 5, and 1 or 2 earns 2 |

Dates such as "April 2026" are deliberately **not** counted as measurable results.

### How matching works

| Metric | Method | What it tells you |
|---|---|---|
| **Text similarity** | TF-IDF (single words and two-word phrases, English stop words removed, sublinear term frequency) and cosine similarity | How much weighted vocabulary the resume and the job share |
| **Skill coverage** | Required skills found on the resume divided by required skills in the job | How many of the job's named skills you list |
| **Semantic similarity** *(optional)* | `all-MiniLM-L6-v2` embeddings. Both texts are split into passages of about 60 words, each job passage is matched to its closest resume passage, and the best matches are averaged | How close the meaning is, even with different words |

The three numbers are **never merged into one score**, because they measure different things. TF-IDF word weights are learned from every job the user can see, never from other users' private jobs or any resumes.

Recommendations are ordered by skill coverage first, with text similarity breaking ties. A switch reverses that priority. No combined score exists.

## Tech stack

| Area | Technology |
|---|---|
| Backend | Python, Django 6.1 |
| Database | PostgreSQL (psycopg 3) |
| Resume processing | PyMuPDF (PDF), python-docx (DOCX) |
| NLP and ML | scikit-learn (TF-IDF, cosine similarity), rule-based parsing with regular expressions, optional Sentence Transformers |
| Frontend | HTML5, CSS3, Bootstrap 5, JavaScript, Chart.js |
| Config and serving | python-decouple, WhiteNoise, gunicorn |
| Hosting | Render (free tier) |

Everything is rendered on the server. There is no separate REST API layer, because the app did not need one.

## Project structure

```
AI-Resume-Analyzer/
├── analyzer/                    # Pure Python analysis logic (no Django imports)
│   ├── data/                    # skills.json, skill_guides.json, sample_jobs.json
│   ├── resume_parser.py         # PDF/DOCX text extraction, contact details, sections
│   ├── skill_extractor.py       # skill matching with word-boundary rules
│   ├── resume_scoring.py        # the completeness score and suggestions
│   ├── job_parser.py            # required vs preferred skills, qualifications
│   ├── job_matcher.py           # TF-IDF, cosine similarity, skill coverage
│   ├── semantic_matcher.py      # optional Sentence Transformers matching
│   ├── skill_gap.py             # study guidance for missing skills
│   ├── recommender.py           # ranking jobs against a resume
│   ├── improver.py              # bullet-point review
│   ├── interview.py             # interview question generator
│   └── roadmap.py               # ordered study plan
├── resume_analyzer/             # Django app (web layer)
│   ├── models.py                # Resume, Skill, ResumeSkill, Job, JobMatch, ResumeAnalysis
│   ├── services.py              # the bridge between views and analyzer/
│   ├── views.py, job_views.py, gap_views.py,
│   │   recommendation_views.py, advanced_views.py
│   ├── forms.py, validators.py, urls.py, admin.py
│   ├── management/commands/     # load_skills, load_sample_jobs, download_semantic_model
│   └── tests*.py                # 140+ automated tests
├── config/                      # settings, URLs, WSGI
├── templates/                   # HTML templates
├── static/                      # CSS and JavaScript
├── sample_data/                 # a fictional sample resume to try the app
├── docs/screenshots/            # images used in this README
├── build.sh                     # build steps used by the hosting platform
├── requirements.txt             # core dependencies
├── requirements-semantic.txt    # optional: adds Sentence Transformers
└── .env.example                 # template for local settings
```

### Database models

| Model | Purpose |
|---|---|
| `Resume` | One uploaded file with its extracted text, parsed details, and owner |
| `Skill` | The master skill list, with aliases and a category |
| `ResumeSkill` | Links a resume to its detected skills, with mention counts |
| `Job` | A job description: shared sample job (no owner) or a private job saved by a user |
| `JobMatch` | One resume compared with one job: the separate metrics, matched and missing skills |
| `ResumeAnalysis` | The completeness score, breakdown, and suggestions for one resume |

Percentages are limited to 0 to 100 by database constraints, skill names are unique ignoring case, a shared sample job can never have an owner, and a resume and job pair can only be matched once.

## Getting started

### Prerequisites

- Python 3.12 or newer (developed on 3.15)
- PostgreSQL 15 or newer
- Git

### 1. Clone and install

```powershell
git clone https://github.com/YOUR_USERNAME/AI-Resume-Analyzer.git
cd AI-Resume-Analyzer
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

On macOS or Linux, use `python3 -m venv venv` and `source venv/bin/activate`.

### 2. Create the database

In `psql` as the `postgres` user:

```sql
CREATE DATABASE resume_analyzer_db;
CREATE USER resume_user WITH PASSWORD 'choose-a-password';
ALTER ROLE resume_user SET client_encoding TO 'utf8';
ALTER ROLE resume_user SET default_transaction_isolation TO 'read committed';
ALTER ROLE resume_user SET timezone TO 'UTC';
ALTER DATABASE resume_analyzer_db OWNER TO resume_user;
GRANT ALL PRIVILEGES ON DATABASE resume_analyzer_db TO resume_user;
-- Only needed to run the tests, which create a temporary database:
ALTER USER resume_user CREATEDB;
```

### 3. Configure

```powershell
copy .env.example .env
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Open `.env`, paste the generated key after `SECRET_KEY=`, and set `DB_PASSWORD` to the password you chose. The `.env` file is ignored by Git and must never be committed.

### 4. Set up and run

```powershell
python manage.py migrate
python manage.py load_skills
python manage.py load_sample_jobs
python manage.py runserver
```

Open http://127.0.0.1:8000/, register an account, and upload `sample_data/sample_resume.docx` (a fictional resume). Then try **Job Matching**, **Recommendations**, **Skill Gap**, and **Career Roadmap**.

### Optional: semantic matching

Semantic similarity needs PyTorch and a language model (a few hundred MB of packages, plus a model of about 90 MB that downloads once). It runs on your computer, and no resume text leaves it.

```powershell
pip install -r requirements-semantic.txt
python manage.py download_semantic_model
```

Then add `SEMANTIC_MATCHING_ENABLED=True` to `.env` and restart the server. Without it, the app works fully and the semantic card says "Not enabled".

## Configuration

| Variable | Purpose | Default |
|---|---|---|
| `SECRET_KEY` | Django secret key | required |
| `DEBUG` | Development mode | `False` |
| `ALLOWED_HOSTS` | Comma-separated host names | `localhost,127.0.0.1` |
| `DB_NAME`, `DB_USER`, `DB_PASSWORD`, `DB_HOST`, `DB_PORT` | Local database connection | required locally |
| `DATABASE_URL` | Full database URL (hosting platforms). Overrides the `DB_*` values | empty |
| `CSRF_TRUSTED_ORIGINS` | Comma-separated `https://` origins | empty |
| `DEMO_MODE` | Shows a "public demo" notice | `False` |
| `SEMANTIC_MATCHING_ENABLED` | Turns on semantic similarity | `False` |
| `SEMANTIC_MODEL_NAME` | Model for semantic matching | `sentence-transformers/all-MiniLM-L6-v2` |

## Testing

```powershell
python manage.py test resume_analyzer
```

The suite has 140+ tests covering the parsers, scoring, matching, ranking, the "never invent anything" rules of the bullet improver, upload validation, and ownership rules (other users get 404, and anonymous visitors are redirected to log in). None of them downloads a model. They mock it.

## Security and privacy

Resumes are personal documents, so privacy shaped the design:

- **Ownership everywhere.** Every query filters by the logged-in user. Another user's resume, job, match, or analysis returns 404.
- **Upload checks.** Extension, size limit, and the real file content (a PDF must have a PDF header, a DOCX must be a valid ZIP containing `word/document.xml`, with a limit on unpacked size). Files are stored under random names.
- **No public file URLs.** Resumes are never served from `/media/`. Only a login-checked view hands them out, always as a download.
- **Deleting really deletes.** Removing a resume removes the database record and the file on disk.
- **Resource limits.** 5 MB per file, 10 resumes and 50 saved jobs per user.
- **Safe errors.** Parser failures return a friendly message, never an internal traceback.
- **Standard Django protections.** CSRF tokens, POST-only logout, and password validators. In production: HTTPS redirect, secure cookies, and HSTS.
- **Secrets stay out of the code.** Configuration comes from environment variables, and `.env` is ignored by Git.
- **Local models.** Semantic matching runs on your machine. Nothing is sent to an external AI service.

## Deployment

The app is deployed on Render's free tier. Free hosting has trade-offs that I accepted for a demo:

- The server sleeps after about 15 minutes without traffic, and the first request afterwards takes about a minute.
- The filesystem is temporary, so **uploaded files disappear when the server restarts**. Analysis results stay in the database, and the pages that need the original file show a friendly message.
- The free PostgreSQL database expires after 30 days.
- Semantic matching is switched off. PyTorch is too heavy for a small instance.
- `DEMO_MODE` shows a notice asking visitors to use fictional resumes only.

`build.sh` installs the dependencies, collects static files, runs migrations, and loads the skill list and sample jobs.

## Limitations

I would rather state these than have you find them:

- **Parsing is rule-based.** Unusual headings, multi-column layouts, and creative templates can fool it. The page shows the extracted text so you can see what the parser saw. There is no OCR, so scanned PDFs are detected and explained, not read.
- **Skills come from a fixed catalog.** A skill that is not in `skills.json` is not detected.
- **"X or Y" counts as both.** A job asking for "Django or Flask" counts both as required.
- **The sample jobs are fictional and generic.** They demonstrate ranking, not the real labour market.
- **TF-IDF only sees words.** "Built" and "developed" are different words to it. Semantic matching helps, and it can also rate related skills (for example Java and Kotlin) as closer than they are, which is why skill coverage stays a separate number.
- **The score is a heuristic.** It reflects my rubric, so a strong student resume with no Experience section loses points that other resumes earn.
- **Rewrites can change meaning.** Swapping "Worked on" for "Built" is a different claim. The page says to use a rewrite only if it is true.
- **Analysis runs inside the web request.** That is fine at this scale. A queue would be the next step.
- **Free-tier storage is temporary** (see Deployment).

## Roadmap

- Private object storage (S3-compatible) for resume files, through `django-storages`
- Background jobs for analysis
- OCR for scanned PDFs
- Alternative skill groups ("Django or Flask")
- A larger skill catalog and guide library
- Continuous integration to run the tests on every push
- Optional LLM-assisted rewriting, with a guard that blocks invented content

## License

Released under the **GNU Affero General Public License v3.0**. See [LICENSE](LICENSE). The license follows from using [PyMuPDF](https://pymupdf.readthedocs.io/), which is AGPL-3.0 (or commercial).

## Disclaimer

This is a learning and portfolio project. The score is not an ATS score, the sample jobs are fictional, and the suggestions are general guidance. Neither the tool nor its output is affiliated with or endorsed by any employer or recruiting platform.

## Author

**ADITYA RAJ**
[LinkedIn](https://www.linkedin.com/in/aditya-raj-71a290152/) · [GitHub](https://github.com/adityaraj1610)
