"""Unit tests for Phase 6B PDF download safety, chunking, atomic FTS5 re-index & RAG."""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest
from sqlalchemy import func, select, text

from backend.agents.arxiv_radar.rag_index import (
    download_preprint_pdf,
    index_preprint_pdf,
    query_preprint_rag,
    retrieve_preprint_chunks,
    sanitize_arxiv_filename,
    sanitize_fts5_query,
)
from backend.agents.arxiv_radar.watcher import upsert_preprints
from backend.database.models import PreprintChunk
from backend.database.session import init_db, session_scope


class _FakeStreamResponse:
    def __init__(self, chunks: list[bytes], status_code: int = 200):
        self._chunks = chunks
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    async def aiter_bytes(self, chunk_size: int = 65536):
        for c in self._chunks:
            yield c

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False


class _FakeAsyncClient:
    def __init__(self, chunks: list[bytes]):
        self._chunks = chunks

    def stream(self, method: str, url: str, headers=None):
        return _FakeStreamResponse(self._chunks)

    async def aclose(self):
        pass


class _FakePage:
    def __init__(self, content: str):
        self._content = content

    def extract_text(self) -> str:
        return self._content


class _FakePdfReader:
    def __init__(self, path: str):
        self.pages = [
            _FakePage("Sparse attention reduces KV cache memory for chain-of-thought reasoning."),
            _FakePage("Experiments on GSM8K show 14 percent lower latency with zero accuracy drop."),
        ]


@pytest.fixture(autouse=True)
def _setup_db():
    init_db()


def test_sanitize_arxiv_filename_windows_safe():
    assert sanitize_arxiv_filename("2501.12345") == "2501.12345.pdf"
    assert sanitize_arxiv_filename("hep-th/9901001") == "hep-th_9901001.pdf"
    assert sanitize_arxiv_filename("../../etc/passwd") == "etc_passwd.pdf"
    with pytest.raises(ValueError):
        sanitize_arxiv_filename("   ")


def test_sanitize_fts5_query_strips_operators():
    q = sanitize_fts5_query('chain-of-thought: "KV cache" AND NOT (foo*)')
    assert "AND" not in q
    assert "NOT" not in q
    assert ":" not in q
    assert "(" not in q
    assert '"chain"' in q


@pytest.mark.asyncio
async def test_download_pdf_validates_magic_header_and_size_cap(tmp_path: Path):
    # Reject non-PDF HTML response
    bad_client = _FakeAsyncClient([b"<html>429 Too Many Requests</html>"])
    with pytest.raises(ValueError, match="not a valid PDF"):
        await download_preprint_pdf(
            "https://arxiv.org/pdf/2612.40001.pdf",
            "2612.40001",
            dest_dir=tmp_path,
            http_client=bad_client,  # type: ignore[arg-type]
        )

    # Reject oversize PDF exceeding cap
    big_client = _FakeAsyncClient([b"%PDF-1.7\n" + b"x" * 200])
    with pytest.raises(ValueError, match="maximum allowed size"):
        await download_preprint_pdf(
            "https://arxiv.org/pdf/2612.40002.pdf",
            "2612.40002",
            dest_dir=tmp_path,
            max_bytes=50,
            http_client=big_client,  # type: ignore[arg-type]
        )

    # Valid PDF succeeds
    ok_client = _FakeAsyncClient([b"%PDF-1.7\nhello pdf"])
    saved = await download_preprint_pdf(
        "https://arxiv.org/pdf/hep-th/9901001.pdf",
        "hep-th/9901001",
        dest_dir=tmp_path,
        http_client=ok_client,  # type: ignore[arg-type]
    )
    assert saved.name == "hep-th_9901001.pdf"
    assert saved.exists()


@pytest.mark.asyncio
async def test_atomic_fts5_reindex_and_grounded_rag(tmp_path: Path):
    fake_pdf = tmp_path / "2612.50001.pdf"
    fake_pdf.write_bytes(b"%PDF-1.7\nfake content")

    ids = upsert_preprints([{
        "arxiv_id": "2612.50001",
        "version": "v1",
        "title": "Sparse Chain-of-Thought Attention",
        "authors": ["Prof. Sparse"],
        "categories": ["cs.LG"],
        "abstract": "Sparse attention for reasoning.",
        "pdf_url": "https://arxiv.org/pdf/2612.50001v1.pdf",
        "abs_url": "https://arxiv.org/abs/2612.50001v1",
        "published_at": datetime.now(timezone.utc),
        "raw_xml": "<entry/>",
    }])
    pid = ids[0]

    with patch("backend.agents.arxiv_radar.rag_index.PdfReader", _FakePdfReader):
        r1 = index_preprint_pdf(pid, fake_pdf)
        r2 = index_preprint_pdf(pid, fake_pdf)  # Re-index atomically (v1 -> v2)

    assert r1["chunks_indexed"] == 2
    assert r2["chunks_indexed"] == 2

    # Verify zero duplicate rows in BOTH PreprintChunk and preprint_chunks_fts
    with session_scope() as session:
        chunk_count = session.execute(
            select(func.count()).select_from(PreprintChunk).where(PreprintChunk.preprint_id == pid)
        ).scalar_one()
        fts_count = session.execute(
            text("SELECT COUNT(*) FROM preprint_chunks_fts WHERE preprint_id = :pid"),
            {"pid": pid},
        ).scalar_one()
    assert chunk_count == 2
    assert fts_count == 2

    # Query with hyphens/operators succeeds without SQL error
    hits = retrieve_preprint_chunks("chain-of-thought: KV cache", arxiv_id="2612.50001")
    assert len(hits) >= 1
    assert hits[0]["page_number"] == 1

    # Grounded RAG returns answer + citations
    fake_router = AsyncMock()
    fake_router.complete.return_value = SimpleNamespace(
        ok=True,
        provider="gemini",
        model="gemini-2.5-flash",
        text="Sparse attention lowers KV cache memory [1].",
        warnings=[],
    )
    rag = await query_preprint_rag("KV cache memory", arxiv_id="2612.50001", router=fake_router)
    assert rag["grounded"] is True
    assert rag["citations"][0]["page_number"] == 1

    # Empty-hit refusal does NOT call LLM
    fake_router.complete.reset_mock()
    empty = await query_preprint_rag("quantum superconductors zzzqqq", arxiv_id="2612.50001", router=fake_router)
    assert empty["grounded"] is False
    assert empty["answer"] == "No grounded passages found"
    assert empty["citations"] == []
    fake_router.complete.assert_not_called()
