#!/usr/bin/env bash
# Runs on the hosting platform each time the app is built. Stops at the first error.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --no-input
python manage.py migrate --no-input
python manage.py load_skills
python manage.py load_sample_jobs

# Optional: create an admin account when all three variables are set.
# (Skip it for a public demo. Nobody needs /admin/ there.)
if [[ -n "${DJANGO_SUPERUSER_USERNAME:-}" && -n "${DJANGO_SUPERUSER_PASSWORD:-}" ]]; then
  python manage.py createsuperuser --no-input --email "${DJANGO_SUPERUSER_EMAIL:-admin@example.com}" || true
fi