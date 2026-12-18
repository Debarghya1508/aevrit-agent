# AEVRIT 2.0 — Privacy Architecture

## 1. Local-First Persistence
- All user state, conversations, runs, knowledge chunks, FTS5 indexes, notifications, and task plans reside locally in SQLite WAL (`data/aevrit.db`).
- Only explicitly authorized local folders are indexed into the Knowledge Base; deleting or excluding a document propagates deletion to chunks, FTS5 entries, and derived memories (`source_doc_id`).

## 2. Enforceable Cloud Boundary
- `allow_cloud_processing` defaults to `False` in `backend/core/configuration.py`.
- **Grounded RAG (`backend/knowledge/rag.py`)**: Blocks cloud synthesis (`privacy_blocked=True`) whenever retrieved evidence includes `private` or `restricted` items and `allow_cloud_processing=False`.
- **Intelligent Model Router (`backend/routing/router.py`)**: Never silently falls back from a private/restricted task to an external cloud provider (`refused_no_compliant_provider`).

## 3. Memory & Fact Integrity
- Verified profile facts (`ProfileFact`, `is_verified=True`) and `approved_preference` entries cannot be silently overridden by `inferred_preference` entries (`approved=False`).
