"""Pytest configuration with isolated temporary SQLite DB and clean sys.path injection."""

from __future__ import annotations

import sys
from collections.abc import Generator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

PROJ_DIR = Path(__file__).resolve().parent.parent
if str(PROJ_DIR) not in sys.path:
    sys.path.insert(0, str(PROJ_DIR))

from backend import db as db_module  # noqa: E402
from backend.app import app  # noqa: E402


@pytest.fixture(autouse=True)
def isolated_sqlite_db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Generator[Path, None, None]:
    """Bind every test to an isolated temporary SQLite database file."""
    db_file = tmp_path / "test_benchmarks.db"
    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{db_file.as_posix()}")
    monkeypatch.setenv("ALLOW_PRIVATE_TARGETS", "false")
    db_module.init_db()
    yield db_file
    if db_module._engine is not None:
        db_module._engine.dispose()
        db_module._engine = None
        db_module._cached_db_url = None


@pytest.fixture()
def client() -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient wired to the isolated database."""
    with TestClient(app) as test_client:
        yield test_client
