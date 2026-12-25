"""Unit tests for Phase 6B arXiv Preprint Watcher & relevance scoring (zero live network)."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from sqlalchemy import select

from backend.agents.arxiv_radar.briefing import score_preprints
from backend.agents.arxiv_radar.watcher import (
    ARXIV_API_URL,
    canonicalize_arxiv_id,
    fetch_recent_preprints,
    parse_arxiv_atom_feed,
    to_utc,
    upsert_preprints,
)
from backend.database.models import ArxivPreprint
from backend.database.session import init_db, session_scope


def _atom_feed(entries: list[dict]) -> str:
    parts = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">',
    ]
    for e in entries:
        authors_xml = "".join(f"<author><name>{a}</name></author>" for a in e.get("authors", ["Alice Smith"]))
        cats_xml = "".join(f'<category term="{c}"/>' for c in e.get("categories", ["cs.AI"]))
        parts.append(
            f"<entry>"
            f"<id>{e['id']}</id>"
            f"<published>{e['published']}</published>"
            f"<updated>{e['published']}</updated>"
            f"<title>{e['title']}</title>"
            f"<summary>{e['abstract']}</summary>"
            f"{authors_xml}{cats_xml}"
            f'<link rel="alternate" type="text/html" href="{e["id"]}"/>'
            f'<link title="pdf" type="application/pdf" href="{e["id"].replace("/abs/", "/pdf/")}.pdf"/>'
            f"</entry>"
        )
    parts.append("</feed>")
    return "\n".join(parts)


@pytest.fixture(autouse=True)
def _setup_db():
    init_db()


def test_canonicalize_arxiv_id():
    assert canonicalize_arxiv_id("http://arxiv.org/abs/2501.12345v2") == ("2501.12345", "v2")
    assert canonicalize_arxiv_id("https://arxiv.org/pdf/2501.12345v3.pdf") == ("2501.12345", "v3")
    assert canonicalize_arxiv_id("2501.99999") == ("2501.99999", "v1")
    assert canonicalize_arxiv_id("hep-th/9901001v4") == ("hep-th/9901001", "v4")


def test_to_utc_handles_naive_and_aware():
    naive = datetime(2026, 1, 1, 12, 0, 0)
    aware_utc = to_utc(naive)
    assert aware_utc is not None and aware_utc.tzinfo == timezone.utc

    ist = timezone(timedelta(hours=5, minutes=30))
    dt_ist = datetime(2026, 1, 1, 17, 30, 0, tzinfo=ist)
    assert to_utc(dt_ist) == datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)


def test_parse_and_dedup_v1_v2():
    now = datetime.now(timezone.utc)
    pub = now.isoformat().replace("+00:00", "Z")
    xml_v1 = _atom_feed([{
        "id": "http://arxiv.org/abs/2612.11111v1",
        "published": pub,
        "title": "Test Dedup Paper v1",
        "abstract": "Initial abstract.",
    }])
    xml_v2 = _atom_feed([{
        "id": "http://arxiv.org/abs/2612.11111v2",
        "published": pub,
        "title": "Test Dedup Paper v2",
        "abstract": "Updated abstract.",
    }])
    e1 = parse_arxiv_atom_feed(xml_v1)
    e2 = parse_arxiv_atom_feed(xml_v2)
    ids1 = upsert_preprints(e1)
    ids2 = upsert_preprints(e2)
    assert ids1 == ids2

    with session_scope() as session:
        rows = session.execute(
            select(ArxivPreprint).where(ArxivPreprint.arxiv_id == "2612.11111")
        ).scalars().all()
        assert len(rows) == 1
        assert rows[0].version == "v2"
        assert rows[0].title == "Test Dedup Paper v2"
        assert rows[0].pdf_url.startswith("https://")


@pytest.mark.asyncio
async def test_fetch_recent_preprints_https_and_48h_filter():
    assert ARXIV_API_URL.startswith("https://")
    now = datetime(2026, 12, 25, 12, 0, 0, tzinfo=timezone.utc)
    fresh_pub = (now - timedelta(hours=10)).isoformat().replace("+00:00", "Z")
    old_pub = (now - timedelta(hours=80)).isoformat().replace("+00:00", "Z")

    xml = _atom_feed([
        {"id": "https://arxiv.org/abs/2612.22221v1", "published": fresh_pub, "title": "Fresh Paper", "abstract": "Recent."},
        {"id": "https://arxiv.org/abs/2612.22222v1", "published": old_pub, "title": "Old Paper", "abstract": "Stale."},
    ])
    mock_client = AsyncMock(spec=httpx.AsyncClient)
    mock_client.get.return_value = httpx.Response(200, text=xml, request=httpx.Request("GET", ARXIV_API_URL))

    res = await fetch_recent_preprints(
        lookback_hours=48,
        categories=["cs.AI"],
        keywords=[],
        now=now,
        http_client=mock_client,
    )
    assert res["ok"] is True
    assert res["fetched_total"] == 2
    assert res["within_lookback"] == 1
    assert res["filtered_older"] == 1
    called_url = mock_client.get.call_args.args[0]
    assert called_url == "https://export.arxiv.org/api/query"


@pytest.mark.asyncio
async def test_score_preprints_uses_arxiv_radar_route():
    pub = datetime.now(timezone.utc)
    ids = upsert_preprints([{
        "arxiv_id": "2612.33331",
        "version": "v1",
        "title": "Grounded Retrieval Agents",
        "authors": ["Dr. Rao"],
        "categories": ["cs.CL"],
        "abstract": "We study citation-grounded RAG agents.",
        "pdf_url": "https://arxiv.org/pdf/2612.33331v1.pdf",
        "abs_url": "https://arxiv.org/abs/2612.33331v1",
        "published_at": pub,
        "raw_xml": "<entry/>",
    }])

    fake_router = AsyncMock()
    fake_router.complete.return_value = SimpleNamespace(
        ok=True,
        provider="gemini",
        model="gemini-2.5-flash",
        text=json.dumps({
            "score": 91,
            "matched_topics": ["RAG", "Agents"],
            "rationale": "Directly aligns with grounded multi-agent retrieval.",
        }),
        warnings=[],
    )
    res = await score_preprints(ids, router=fake_router)
    assert res["scored_count"] == 1
    assert fake_router.complete.call_args.args[0] == "arxiv_radar"

    with session_scope() as session:
        row = session.get(ArxivPreprint, ids[0])
        assert row.relevance_score == 91.0
        assert "RAG" in (row.matched_topics or [])
