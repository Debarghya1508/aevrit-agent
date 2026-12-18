# AEVRIT 2.0 — Knowledge & Memory System

## 1. Local Document Ingestion (Phase 11)
- **Authorized Sources Only (`KnowledgeSource`)**: Only folders explicitly authorized by the user are scanned (`backend/knowledge/ingest.py`).
- **Supported Formats**: `.pdf` (`pypdf`), `.docx` (`python-docx`), `.txt`, `.md`, `.csv`, and source code (`.py`, `.ts`, `.tsx`, `.js`, `.jsx`, `.json`, `.yaml`, `.yml`, `.sql`, `.css`, `.html`).
- **Incremental Indexing**: SHA-256 `content_hash` + `mtime` tracking skips unchanged files, updates modified files, and propagates deletions from disk or user exclusions to `KnowledgeChunk`, `knowledge_chunks_fts`, and derived `MemoryEntry` rows (`source_doc_id`).
- **Untrusted Data Isolation**: Extracted document text is scrubbed for secret patterns (`sanitize_memory_text`) and wrapped in `<UNTRUSTED_DOCUMENT_DATA>` tags during RAG synthesis.

## 2. Hybrid Retrieval & Grounded RAG
- **Lexical Search**: SQLite FTS5 virtual table (`knowledge_chunks_fts`, `tokenize='porter unicode61'`) with BM25 ranking.
- **Semantic Vector Search**: Lightweight 128-dim L2-normalized local hashed subword/word vector projection (`backend/knowledge/embeddings.py`), requiring `0 MB` GPU VRAM.
- **Fusion & Critic Retry (`backend/knowledge/retriever.py`, `rag.py`)**: Reciprocal Rank Fusion (`k = 60`), 1 bounded critic retry on sparse results, bounded context budget (`4500` chars), verifiable `[Source N]` citations, and `insufficient_evidence` detection.
- **Privacy Boundary**: When `allow_cloud_processing=False` and evidence contains `private` or `restricted` items, external cloud synthesis is blocked (`privacy_blocked=True`) and a deterministic local summary is returned.

## 3. Advanced Memory Architecture (`backend/memory/store.py`)
- **Categories**: `working` (with TTL `expires_at`), `episodic`, `semantic`, `procedural`, `approved_preference`, `inferred_preference`, `task_outcome`, `reusable_procedure`.
- **Governance**: Inferred preferences (`approved=False`) never override verified `ProfileFact` or `approved_preference` records; contradiction detection surfaces conflicts explicitly; `consolidate_memories()` expires stale working memory and deduplicates entries.
