import logging
import os
import secrets

from dotenv import load_dotenv

load_dotenv()
log = logging.getLogger("skillmatch")

# AI actions (analysis or tailored resume) allowed per organisation per calendar month.
# Change these numbers to match the plans you sell.
PLANS = {
    "free": {"label": "Free", "runs": 15},
    "pro": {"label": "Pro", "runs": 500},
    "business": {"label": "Business", "runs": 5000},
}


# Sections of the resume the AI can rewrite one at a time, and how many such rewrites count as ONE AI run
REWRITE_SECTIONS = ("summary", "skills", "projects", "experience")
REWRITES_PER_RUN = 4
# Writing-pattern boxes in Settings: one per section plus 'words to use' / 'words to avoid'. Max characters each.
PATTERN_KEYS = ("summary", "skills", "projects", "experience", "use_words", "avoid_words")
PATTERN_MAX = 1000


def normalize_db_url(url: str) -> str:
    """Render (and Heroku) give postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg 3 driver name."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


class Settings:
    def __init__(self) -> None:
        self.database_url = normalize_db_url(os.getenv("DATABASE_URL", "sqlite:///./skillmatch.db"))
        key = os.getenv("SECRET_KEY", "").strip()
        if not key:
            key = secrets.token_urlsafe(48)
            log.warning("SECRET_KEY is not set: using a temporary key. Logins will be invalidated on every restart. "
                        "Set SECRET_KEY in .env for any real deployment.")
        self.secret_key = key
        self.token_minutes = int(os.getenv("TOKEN_MINUTES", str(60 * 24 * 7)))
        self.admin_token = os.getenv("ADMIN_TOKEN", "").strip()   # empty = admin endpoints disabled


settings = Settings()
