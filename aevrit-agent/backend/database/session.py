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
    with _engine.begin() as conn:
        migrations = {
            "chat_sessions": [
                ("hermes_session_id", "VARCHAR(128) NULL"),
            ],
            "scheduled_jobs": [
                ("schedule_spec", "JSON NULL"),
                ("timezone", "VARCHAR(64) DEFAULT 'Asia/Kolkata'"),
                ("is_one_time", "BOOLEAN DEFAULT 0"),
                ("missed_policy", "VARCHAR(24) DEFAULT 'run_once'"),
                ("max_retries", "INTEGER DEFAULT 2"),
                ("last_output", "JSON NULL"),
            ],
            "job_runs": [
                ("attempt", "INTEGER DEFAULT 1"),
                ("trigger_type", "VARCHAR(24) DEFAULT 'scheduled'"),
            ],
            "chat_messages": [
                ("meta", "JSON NULL"),
            ],
            "memory_entries": [
                ("confidence", "FLOAT DEFAULT 1.0"),
                ("sensitivity", "VARCHAR(24) DEFAULT 'private'"),
                ("last_accessed_at", "DATETIME NULL"),
                ("expires_at", "DATETIME NULL"),
                ("source_doc_id", "INTEGER NULL"),
                ("superseded_by", "INTEGER NULL"),
            ],
            "knowledge_chunks": [
                ("embedding_model", "VARCHAR(96) DEFAULT 'hashed-subword-128d'"),
            ],
            "approvals": [
                ("agent_type", "VARCHAR(32) DEFAULT 'system_action'"),
                ("priority", "VARCHAR(16) DEFAULT 'normal'"),
                ("match_score", "FLOAT NULL"),
                ("model_used", "VARCHAR(96) NULL"),
                ("summary", "TEXT NULL"),
                ("approval_token", "VARCHAR(256) NULL"),
                ("execution_result", "JSON NULL"),
                ("user_feedback", "TEXT NULL"),
            ],
            "task_plans": [
                ("replan_count", "INTEGER DEFAULT 0"),
                ("max_replans", "INTEGER DEFAULT 2"),
                ("replan_history", "JSON NULL"),
                ("artifacts_json", "JSON NULL"),
                ("goal_contract_json", "JSON NULL"),
                ("verification_json", "JSON NULL"),
            ],
        }
        for table, cols_to_add in migrations.items():
            existing = {c[1] for c in conn.execute(text(f"PRAGMA table_info({table})")).fetchall()}
            for col_name, col_def in cols_to_add:
                if col_name not in existing:
                    conn.execute(text(f"ALTER TABLE {table} ADD COLUMN {col_name} {col_def}"))

        # FTS5 virtual table for fast local lexical retrieval over knowledge chunks
        conn.execute(text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_chunks_fts USING fts5("
            "chunk_id UNINDEXED, doc_id UNINDEXED, title, content, tokenize='porter unicode61'"
            ")"
        ))
        # FTS5 virtual table for grounded local RAG over indexed arXiv preprint chunks
        conn.execute(text(
            "CREATE VIRTUAL TABLE IF NOT EXISTS preprint_chunks_fts USING fts5("
            "chunk_id UNINDEXED, preprint_id UNINDEXED, arxiv_id UNINDEXED, title, content, tokenize='porter unicode61'"
            ")"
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
