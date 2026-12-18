"""Database integrity checks, automated SQLite online backups, verification, restore, and orphan scan."""
import hashlib
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import select, text

from backend.core.configuration import get_settings
from backend.database.models import Document
from backend.database.session import session_scope


def _resolve_sqlite_path(db_url: str | None = None) -> Path:
    url = db_url or get_settings().database_url
    if not url.startswith("sqlite:///"):
        raise ValueError(f"Only sqlite:/// URLs are supported for local backup, got: {url}")
    return Path(url.replace("sqlite:///", "", 1)).resolve()


def check_database_integrity(db_path: Path | None = None) -> dict[str, Any]:
    target = db_path or _resolve_sqlite_path()
    if not target.exists():
        return {"ok": False, "error": f"Database file not found: {target}"}
    conn = sqlite3.connect(str(target))
    try:
        res = conn.execute("PRAGMA integrity_check").fetchone()
        ok = bool(res and str(res[0]).lower() == "ok")
        return {"ok": ok, "result": str(res[0]) if res else "unknown", "size_bytes": target.stat().st_size}
    finally:
        conn.close()


def create_verified_backup(backup_dir: Path | None = None, db_path: Path | None = None) -> dict[str, Any]:
    """Create a consistent SQLite online backup, SHA-256 digest, and integrity verification."""
    src = db_path or _resolve_sqlite_path()
    out_dir = backup_dir or (src.parent / "backups")
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S_%fZ")
    dst = out_dir / f"{src.stem}_{ts}.db"
    counter = 1
    while dst.exists():
        dst = out_dir / f"{src.stem}_{ts}_{counter}.db"
        counter += 1

    src_conn = sqlite3.connect(str(src))
    dst_conn = sqlite3.connect(str(dst))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()

    integrity = check_database_integrity(dst)
    if not integrity["ok"]:
        raise RuntimeError(f"Backup failed integrity check: {integrity}")
    sha256 = hashlib.sha256(dst.read_bytes()).hexdigest()
    return {
        "ok": True,
        "backup_path": str(dst),
        "size_bytes": dst.stat().st_size,
        "sha256": sha256,
        "integrity": integrity["result"],
    }


def restore_from_backup(backup_path: Path, target_db_path: Path) -> dict[str, Any]:
    """Verify backup integrity and atomically restore it to target_db_path (for isolated/recovery use)."""
    if not backup_path.exists():
        raise FileNotFoundError(f"Backup file not found: {backup_path}")
    integrity = check_database_integrity(backup_path)
    if not integrity["ok"]:
        raise RuntimeError(f"Cannot restore corrupted backup: {integrity}")
    target_db_path.parent.mkdir(parents=True, exist_ok=True)
    tmp_dst = target_db_path.with_suffix(".restoring.db")
    shutil.copy2(backup_path, tmp_dst)
    tmp_dst.replace(target_db_path)
    post = check_database_integrity(target_db_path)
    return {"ok": post["ok"], "restored_path": str(target_db_path), "integrity": post["result"]}


def detect_orphaned_artifacts() -> dict[str, Any]:
    """Detect GeneratedDocument DB rows missing files on disk and files on disk unreferenced by DB."""
    docs_dir = Path(get_settings().documents_dir).resolve()
    missing_on_disk: list[dict[str, Any]] = []
    referenced_paths: set[str] = set()

    with session_scope() as session:
        rows = session.execute(select(Document)).scalars().all()
        for r in rows:
            p = Path(r.file_path).resolve() if r.file_path else None
            if p:
                referenced_paths.add(str(p).lower())
                if not p.exists():
                    missing_on_disk.append({"id": r.id, "doc_type": r.doc_type, "file_path": r.file_path})

    unreferenced_files: list[str] = []
    if docs_dir.exists():
        for f in docs_dir.iterdir():
            if f.is_file() and f.suffix.lower() in (".docx", ".md") and not f.name.startswith(("research_", "mission_report_")):
                if str(f.resolve()).lower() not in referenced_paths:
                    unreferenced_files.append(str(f))

    return {
        "missing_on_disk_count": len(missing_on_disk),
        "missing_on_disk": missing_on_disk,
        "unreferenced_files_count": len(unreferenced_files),
        "unreferenced_files": unreferenced_files[:20],
    }
