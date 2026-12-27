"""Settings for running in public, read from environment variables and checked at startup."""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field

LOCAL_FRONTEND = "http://localhost:3000"
MIN_SECRET_LENGTH = 32
REQUIRED_IN_PRODUCTION = [
    "BACKEND_SHARED_SECRET",
    "VISITOR_HASH_SALT",
    "GOOGLE_API_KEY",
    "SUPABASE_URL",
    "SUPABASE_SECRET_KEY",
    "TAVILY_API_KEY",
]


class SettingsError(Exception):
    """A variable is missing or wrong. The app must not start."""


@dataclass(frozen=True)
class Settings:
    production: bool
    enable_upload: bool
    allowed_origins: list[str]
    # repr=False: never print them, not even in a stack trace.
    shared_secret: str = field(repr=False)
    visitor_salt: str = field(repr=False)
    daily_limit_total: int
    daily_limit_per_visitor: int
    max_concurrent: int
    max_question_chars: int


def is_production(env: Mapping[str, str] = os.environ) -> bool:
    """The Dockerfile sets APP_ENV=production. Anything unknown is an error, not "development"."""
    value = env.get("APP_ENV", "").strip().lower() or "development"
    if value not in ("development", "production"):
        raise SettingsError(f'APP_ENV must be "development" or "production", not "{value}".')
    return value == "production"


def _number(env: Mapping[str, str], name: str, default: int, minimum: int) -> int:
    text = env.get(name, "").strip() or str(default)
    if not text.isdecimal() or int(text) < minimum:
        raise SettingsError(f"{name} must be a whole number, {minimum} or higher.")
    return int(text)


def load_settings(env: Mapping[str, str] = os.environ) -> Settings:
    """Read all settings, or raise a SettingsError that names the problem but no values."""
    production = is_production(env)
    if production:
        missing = [name for name in REQUIRED_IN_PRODUCTION if not env.get(name, "").strip()]
        if missing:
            raise SettingsError(f"Missing in production: {', '.join(missing)}")
        for name in ("BACKEND_SHARED_SECRET", "VISITOR_HASH_SALT"):
            if len(env[name].strip()) < MIN_SECRET_LENGTH:
                raise SettingsError(f"{name} must have at least {MIN_SECRET_LENGTH} characters.")

    # In production there is no localhost default: without FRONTEND_ORIGIN, no other site has access.
    origins = env.get("FRONTEND_ORIGIN", "") or ("" if production else LOCAL_FRONTEND)
    return Settings(
        production=production,
        enable_upload=env.get("ENABLE_UPLOAD", "").strip().lower() == "true",
        allowed_origins=[o.strip().rstrip("/") for o in origins.split(",") if o.strip()],
        shared_secret=env.get("BACKEND_SHARED_SECRET", "").strip(),
        visitor_salt=env.get("VISITOR_HASH_SALT", "").strip(),
        daily_limit_total=_number(env, "DAILY_LIMIT_TOTAL", 30, minimum=0),
        daily_limit_per_visitor=_number(env, "DAILY_LIMIT_PER_VISITOR", 10, minimum=0),
        max_concurrent=_number(env, "MAX_CONCURRENT_QUESTIONS", 2, minimum=1),
        max_question_chars=_number(env, "MAX_QUESTION_CHARS", 500, minimum=1),
    )
