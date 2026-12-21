"""SQLAlchemy 2.0 engine and session management with explicit pooling."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from optz_spark.config import Settings, get_settings
from optz_spark.db.models import Base

_ENGINE: Engine | None = None
_SESSION_FACTORY: sessionmaker[Session] | None = None


def configure_database(
    database_url: str | None = None,
    settings: Settings | None = None,
    create_tables: bool = True,
) -> Engine:
    """Initialize SQLAlchemy engine and session factory with timeouts & pooling.

    Args:
        database_url: Explicit SQLAlchemy database URL override (supports
            PostgreSQL or SQLite for isolated unit tests).
        settings: Optional Settings override when ``database_url`` is omitted.
        create_tables: Create missing tables immediately when True.

    Returns:
        Configured SQLAlchemy Engine.
    """
    global _ENGINE, _SESSION_FACTORY
    cfg = settings or get_settings()
    url = database_url or cfg.sqlalchemy_database_url

    engine_kwargs: dict[str, Any] = {
        "future": True,
        "pool_pre_ping": True,
    }
    if url.startswith("sqlite"):
        engine_kwargs["connect_args"] = {"check_same_thread": False}
    else:
        timeout_ms = max(int(cfg.db_statement_timeout_ms), 1000)
        engine_kwargs["pool_size"] = max(int(cfg.db_pool_size), 2)
        engine_kwargs["max_overflow"] = max(int(cfg.db_max_overflow), 0)
        engine_kwargs["pool_recycle"] = max(
            int(cfg.db_pool_recycle_seconds), 60
        )
        engine_kwargs["connect_args"] = {
            "connect_timeout": 5,
            "options": f"-c statement_timeout={timeout_ms}",
        }

    if _ENGINE is not None:
        _ENGINE.dispose()

    engine = create_engine(url, **engine_kwargs)
    if create_tables:
        Base.metadata.create_all(engine)

    _ENGINE = engine
    _SESSION_FACTORY = sessionmaker(
        bind=engine,
        autoflush=False,
        expire_on_commit=False,
        class_=Session,
    )
    return engine


def close_database() -> None:
    """Dispose of the active SQLAlchemy engine and connection pool."""
    global _ENGINE, _SESSION_FACTORY
    if _ENGINE is not None:
        _ENGINE.dispose()
    _ENGINE = None
    _SESSION_FACTORY = None


def get_engine() -> Engine:
    """Return active SQLAlchemy Engine, initializing from Settings if needed."""
    if _ENGINE is None:
        configure_database()
    assert _ENGINE is not None
    return _ENGINE


@contextmanager
def session_scope() -> Iterator[Session]:
    """Provide a transactional SQLAlchemy session scope.

    Yields:
        Active SQLAlchemy Session committed on clean exit.
    """
    if _SESSION_FACTORY is None:
        configure_database()
    assert _SESSION_FACTORY is not None
    session = _SESSION_FACTORY()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
