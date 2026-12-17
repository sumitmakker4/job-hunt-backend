import os
from pathlib import Path

from dotenv import load_dotenv

BACKEND_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BACKEND_DIR / ".env")  # all settings live in backend/.env

DB_PATH = Path(os.getenv("DB_PATH", BACKEND_DIR / "jobs.db"))
# Set DATABASE_URL (postgres://...) to use Postgres, e.g. a free Neon database when deployed.
# Without it, a local SQLite file (DB_PATH) is used.
DATABASE_URL = os.getenv("DATABASE_URL", "").strip()

# ---- accounts (stored in the database; create them with `python -m app.manage create-user`)
# How long a login lasts
SESSION_DAYS = int(os.getenv("SESSION_DAYS", "30"))
# Optional starting location for new accounts (each person can change theirs in the app).
# DEFAULT_COUNTRY is a 2-letter code (US, GB, IN, DE, ...); DEFAULT_CITY e.g. "London" or "Bengaluru".
DEFAULT_COUNTRY = os.getenv("DEFAULT_COUNTRY", "").strip().upper()
DEFAULT_CITY = os.getenv("DEFAULT_CITY", "").strip()
# Set to 1 when served over https (Render) so the login cookie is https-only.
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "").strip().lower() in ("1", "true", "yes")
# Private folder (not in git) with resume JSON files to import for users on first start.
FONTS_DIR = Path(__file__).resolve().parent / "fonts"

RAPIDAPI_KEY = os.getenv("RAPIDAPI_KEY", "").strip()
ADZUNA_APP_ID = os.getenv("ADZUNA_APP_ID", "").strip()
ADZUNA_APP_KEY = os.getenv("ADZUNA_APP_KEY", "").strip()

# How many result pages JSearch pulls for the on-site query in your city, per resume.
# Every page costs one request from the free monthly quota.
JSEARCH_LOCAL_PAGES = int(os.getenv("JSEARCH_LOCAL_PAGES") or os.getenv("JSEARCH_NCR_PAGES") or "2")
JSEARCH_MONTHLY_LIMIT = int(os.getenv("JSEARCH_MONTHLY_LIMIT", "200"))
# Each non-admin user can use at most this many JSearch requests a month (admin: up to the total).
JSEARCH_USER_LIMIT = int(os.getenv("JSEARCH_USER_LIMIT", "60"))


# Jobs not seen in any fetch for this many days, and not tracked, are deleted.
STALE_DAYS = int(os.getenv("STALE_DAYS", "60"))

USER_AGENT = "Mozilla/5.0 (X11; Linux x86_64) job-hunt/1.0"
