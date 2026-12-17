"""Database session management — SQLite WAL, transactional writes."""
from contextlib import contextmanager
from collections.abc import Iterator

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

from backend.core.configuration import get_settings
from backend.database.models import Base

SETTINGS = get_settings()

DB_PATH = SETTINGS.database_url.replace("sqlite:///", "")
_engine = create_engine(
    SETTINGS.database_url,
    connect_args={"check_same_thread": False},
    future=True,
)


@event.listens_for(_engine, "connect")
def _set_sqlite_pragma(dbapi_connection, connection_record):  # noqa: ANN001
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA journal_mode=WAL")
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.execute("PRAGMA synchronous=NORMAL")
    cursor.close()


_SessionLocal = sessionmaker(bind=_engine, expire_on_commit=False, future=True)


def init_db() -> None:
    """Create all tables and apply lightweight SQLite column migrations.

    Alembic handles migrations after first release; for now `create_all`
    plus explicit ALTER TABLE statements keep existing databases compatible
    with newly added (nullable) columns.
    """
    from pathlib import Path
    from sqlalchemy import text

    Path(DB_PATH).parent.mkdir(parents=True, exist_ok=True)
    Base.metadata.create_all(_engine)

    # --- Lightweight column migrations (idempotent) ---
    # Phase 2: ChatSession.hermes_session_id for native Hermes session continuity.
    with _engine.begin() as conn:
        cols = conn.execute(text("PRAGMA table_info(chat_sessions)")).fetchall()
        col_names = {c[1] for c in cols}
        if "hermes_session_id" not in col_names:
            conn.execute(text(
                "ALTER TABLE chat_sessions ADD COLUMN hermes_session_id VARCHAR(128) NULL"
            ))


@contextmanager
def session_scope() -> Iterator[Session]:
    """Transactional scope: commit on success, rollback on error."""
    session = _SessionLocal()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
