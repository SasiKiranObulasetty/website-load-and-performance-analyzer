"""Application configuration driven by environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = BASE_DIR / "data" / "benchmarks.db"


@dataclass(frozen=True)
class Settings:
    """Runtime settings for the load analyzer service."""

    app_name: str
    database_url: str
    max_requests_limit: int
    max_concurrency_limit: int
    max_timeout_seconds: float
    allow_private_targets: bool


def get_settings() -> Settings:
    """Read runtime settings dynamically from environment variables."""
    db_url = os.getenv("DATABASE_URL")
    if not db_url:
        DEFAULT_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        db_url = f"sqlite:///{DEFAULT_DB_PATH.as_posix()}"

    return Settings(
        app_name=os.getenv("APP_NAME", "Website Load & Performance Analyzer"),
        database_url=db_url,
        max_requests_limit=int(os.getenv("MAX_REQUESTS_LIMIT", "5000")),
        max_concurrency_limit=int(os.getenv("MAX_CONCURRENCY_LIMIT", "200")),
        max_timeout_seconds=float(os.getenv("MAX_TIMEOUT_SECONDS", "30.0")),
        allow_private_targets=os.getenv("ALLOW_PRIVATE_TARGETS", "false").lower() == "true",
    )
