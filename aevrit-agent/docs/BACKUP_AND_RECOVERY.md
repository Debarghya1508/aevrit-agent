# AEVRIT 3.2.2 — Database Backup & Recovery (`docs/BACKUP_AND_RECOVERY.md`)

## Implementation (`backend/database/backup.py`)
- **`check_database_integrity()`**: Runs SQLite `PRAGMA integrity_check` and reports file size.
- **`create_verified_backup()`**: Uses SQLite's native online `Connection.backup()` API to snapshot `aevrit.db` into `data/backups/`, verifies `PRAGMA integrity_check == "ok"`, and returns a SHA-256 digest. Exposed via `POST /api/diagnostics/backup` and Settings UI.
- **`restore_from_backup()`**: Verifies backup integrity before atomically replacing target DB via temp file rename.
- **`detect_orphaned_artifacts()`**: Scans `Document` records for missing disk files and `data/documents` for unreferenced `.docx`/`.md` files.

## Verification Evidence
- `test_db_backup_verify_restore_and_integrity` (`tests/unit/test_hardening_v322.py`) verified isolated DB backup, SHA-256/integrity check, and atomic restore with row preservation.
- Live `data/aevrit.db` was never overwritten or reset during testing.
