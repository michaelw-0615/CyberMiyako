
"""
CyberMiyako - Social Watch Configuration
"""

import os
from pathlib import Path

from dotenv import load_dotenv


# ========================================
# Project paths
# ========================================

MODULE_DIR = Path(__file__).resolve().parent

BACKEND_DIR = MODULE_DIR.parent

PROJECT_ROOT = BACKEND_DIR.parent


# ========================================
# Environment configuration
# ========================================

load_dotenv(BACKEND_DIR / ".env")


def resolve_path(value: str) -> Path:
    """
    Resolve relative paths against backend/.
    """

    path = Path(value).expanduser()

    if path.is_absolute():
        return path.resolve()

    return (BACKEND_DIR / path).resolve()


# ========================================
# Social Watch configuration
# ========================================

SOCIAL_WATCH_ENABLED = (
    os.getenv("SOCIAL_WATCH_ENABLED", "true")
    .strip()
    .lower()
    in {"true", "1", "yes"}
)


SOCIAL_DB_PATH = resolve_path(
    os.getenv(
        "SOCIAL_DB_PATH",
        "../data/social/social.sqlite",
    )
)


SOCIAL_SOURCES_PATH = resolve_path(
    os.getenv(
        "SOCIAL_SOURCES_PATH",
        "../data/social/sources.json",
    )
)


SOCIAL_POLL_INTERVAL_SECONDS = int(
    os.getenv(
        "SOCIAL_POLL_INTERVAL_SECONDS",
        "900",
    )
)


SOCIAL_HTTP_TIMEOUT_SECONDS = float(
    os.getenv(
        "SOCIAL_HTTP_TIMEOUT_SECONDS",
        "20",
    )
)


# ========================================
# Platform credentials
# ========================================

YOUTUBE_API_KEY = os.getenv(
    "YOUTUBE_API_KEY",
    "",
)

X_BEARER_TOKEN = os.getenv(
    "X_BEARER_TOKEN",
    "",
)

INSTAGRAM_ACCESS_TOKEN = os.getenv(
    "INSTAGRAM_ACCESS_TOKEN",
    "",
)

X_INITIAL_FETCH_LIMIT = int(os.getenv("X_INITIAL_FETCH_LIMIT", "10"))
X_INCREMENTAL_FETCH_LIMIT = int(os.getenv("X_INCREMENTAL_FETCH_LIMIT", "100"))
X_MAX_PAGES_PER_POLL = int(os.getenv("X_MAX_PAGES_PER_POLL", "5"))
if not (5 <= X_INITIAL_FETCH_LIMIT <= 100 and 5 <= X_INCREMENTAL_FETCH_LIMIT <= 100 and X_MAX_PAGES_PER_POLL >= 1):
    raise ValueError("Invalid X polling configuration.")
