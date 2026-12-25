"""Mocked unit tests for Phase 3 academic discovery (zero live network calls)."""
from __future__ import annotations

import httpx
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.agents.prof_outreach import discovery
from backend.database import session as db_session
from backend.database.models import Base, PaperSource, ProfessorContact


@pytest.fixture
def isolated_db(tmp_path, monkeypatch):
    db_file = tmp_path / "test_prof_discovery.db"
    eng = create_engine(f"sqlite:///{db_file.as_posix()}", future=True)
    SessionLocal = sessionmaker(bind=eng, autoflush=False, autocommit=False, expire_on_commit=False)
    Base.metadata.create_all(eng)
    monkeypatch.setattr(db_session, "_engine", eng)
    monkeypatch.setattr(db_session, "_SessionLocal", SessionLocal)
    yield eng
    eng.dispose()


def _mock_transport(s2_status: int = 200):
    def handler(request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host == "api.openalex.org":
            assert "AEVRIT-JARVIS" in request.headers.get("User-Agent", "")
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "id": "https://openalex.org/W12345",
                            "title": "Efficient Inference for Reasoning LLMs",
                            "publication_year": 2025,
                            "primary_location": {
                                "landing_page_url": "https://example.edu/paper1",
                                "source": {"display_name": "NeurIPS"},
                            },
                            "abstract_inverted_index": {"Efficient": [0], "inference": [1], "scales": [2]},
                            "authorships": [
                                {
                                    "author": {"id": "https://openalex.org/A1", "display_name": "Dr. Asha Rao"},
                                    "institutions": [{"display_name": "IISc Bengaluru"}],
                                }
                            ],
                        }
                    ]
                },
            )
        if host == "api.semanticscholar.org":
            if s2_status == 429:
                return httpx.Response(429, json={"message": "Rate limit exceeded"})
            return httpx.Response(
                200,
                json={
                    "data": [
                        {
                            "paperId": "s2-paper-99",
                            "title": "Sparse Routing in Agentic Transformers",
                            "year": 2025,
                            "venue": "ICML",
                            "url": "https://www.semanticscholar.org/paper/s2-paper-99",
                            "abstract": "We propose sparse routing.",
                            "authors": [
                                {
                                    "authorId": "s2-auth-77",
                                    "name": "Prof. Vikram Nair",
                                    "affiliations": ["IIT Bombay"],
                                }
                            ],
                        }
                    ]
                },
            )
        if host == "export.arxiv.org":
            xml = """<?xml version="1.0" encoding="UTF-8"?>
            <feed xmlns="http://www.w3.org/2005/Atom" xmlns:arxiv="http://arxiv.org/schemas/atom">
              <entry>
                <id>http://arxiv.org/abs/2501.00001v1</id>
                <published>2025-01-10T00:00:00Z</published>
                <title>Test-Time Planning with Small Models</title>
                <summary>Planning improves reasoning accuracy.</summary>
                <arxiv:comment>Contact: meera@iitm.ac.in</arxiv:comment>
                <author>
                  <name>Dr. Meera Iyer</name>
                  <arxiv:affiliation>IIT Madras</arxiv:affiliation>
                </author>
              </entry>
            </feed>"""
            return httpx.Response(200, text=xml, headers={"Content-Type": "application/xml"})
        return httpx.Response(404)

    return httpx.MockTransport(handler)


@pytest.mark.asyncio
async def test_semantic_scholar_429_graceful_fallback(isolated_db):
    async with httpx.AsyncClient(transport=_mock_transport(s2_status=429)) as client:
        res = await discovery.discover_professors(
            topics=["efficient inference"],
            institutions=["IISc Bengaluru"],
            per_source_limit=3,
            client=client,
        )

    assert res["semantic_scholar_rate_limited"] is True
    assert "openalex" in res["sources_queried"]
    assert "arxiv" in res["sources_queried"]
    assert "semantic_scholar" not in res["sources_queried"]
    assert res["discovered_professors"] >= 2
    assert res["new_papers"] >= 2
    assert any("429" in w for w in res["warnings"])


@pytest.mark.asyncio
async def test_unverified_and_missing_email_never_fabricated(isolated_db):
    async with httpx.AsyncClient(transport=_mock_transport(s2_status=200)) as client:
        await discovery.discover_professors(
            topics=["agentic AI"],
            institutions=["IISc Bengaluru"],
            per_source_limit=3,
            client=client,
        )

    profs = discovery.list_professors()
    by_name = {p["name"]: p for p in profs}

    # OpenAlex author had no published email -> must stay None & unverified.
    asha = by_name["Dr. Asha Rao"]
    assert asha["email"] is None
    assert asha["email_verified"] is False

    # arXiv author explicitly published institutional email matching IIT Madras domain.
    meera = by_name["Dr. Meera Iyer"]
    assert meera["email"] == "meera@iitm.ac.in"
    assert meera["email_verified"] is True

    # Verbatim raw_response must be stored in paper_sources.
    with db_session.session_scope() as session:
        papers = session.query(PaperSource).all()
        assert len(papers) == 3
        for p in papers:
            assert isinstance(p.raw_response, dict)
            assert p.raw_response


def test_email_domain_alignment_rejects_webmail_and_mismatch():
    assert discovery.email_matches_institution("prof@iisc.ac.in", institution="IISc Bengaluru") is True
    assert discovery.email_matches_institution("prof@gmail.com", institution="IISc Bengaluru") is False
    assert discovery.email_matches_institution("prof@random.org", institution="IIT Delhi") is False
    assert discovery.is_valid_email("not-an-email") is False
    assert discovery.is_valid_email("prof@iitb.ac.in") is True
