"""SQLite database setup and SQLAlchemy session management."""

from __future__ import annotations

from collections.abc import Generator
from threading import Lock

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from backend.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class for SQLAlchemy ORM models."""


_engine_lock = Lock()
_cached_db_url: str | None = None
_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _build_engine(database_url: str) -> Engine:
    connect_args = {"check_same_thread": False} if database_url.startswith("sqlite") else {}
    return create_engine(database_url, connect_args=connect_args, future=True)


def get_engine() -> Engine:
    """Return the active SQLAlchemy engine, rebinding if DATABASE_URL changed."""
    global _cached_db_url, _engine, _session_factory
    settings = get_settings()
    with _engine_lock:
        if _engine is None or _cached_db_url != settings.database_url:
            if _engine is not None:
                _engine.dispose()
            _engine = _build_engine(settings.database_url)
            _session_factory = sessionmaker(
                bind=_engine,
                autoflush=False,
                autocommit=False,
                expire_on_commit=False,
            )
            _cached_db_url = settings.database_url
        return _engine


def get_session_factory() -> sessionmaker[Session]:
    """Return the bound sessionmaker."""
    get_engine()
    assert _session_factory is not None
    return _session_factory


def init_db() -> None:
    """Create database tables idempotently."""
    import backend.models  # noqa: F401  Ensure ORM models are registered on Base.metadata

    engine = get_engine()
    Base.metadata.create_all(bind=engine)


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    session_factory = get_session_factory()
    db = session_factory()
    try:
        yield db
    finally:
        db.close()
