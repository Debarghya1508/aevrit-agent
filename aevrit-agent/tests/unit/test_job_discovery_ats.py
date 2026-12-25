"""Mocked unit tests for Job Hunter ATS & RSS discovery (Phase 4)."""
from __future__ import annotations

import pytest
from sqlalchemy import delete

from backend.agents.job_hunter import discovery
from backend.database.models import Application, Approval, ApprovalEvent, Document, JobApplicationRun, Opportunity, OpportunityScore
from backend.database.session import init_db, session_scope


@pytest.fixture(autouse=True)
def _clean_db():
    init_db()
    with session_scope() as session:
        session.execute(delete(JobApplicationRun))
        session.execute(delete(OpportunityScore))
        session.execute(delete(Application))
        session.execute(delete(Document))
        session.execute(delete(ApprovalEvent))
        session.execute(delete(Approval).where(Approval.agent_type == "job_apply"))
        session.execute(delete(Opportunity))
    yield


def test_parse_greenhouse_jobs():
    sample = {
        "jobs": [
            {
                "id": 101,
                "title": "AI Research Intern",
                "absolute_url": "https://boards.greenhouse.io/acme/jobs/101/",
                "location": {"name": "Remote - India"},
                "content": "<p>Build <b>LLM</b> agents.</p>",
            }
        ]
    }
    parsed = discovery.parse_greenhouse_jobs("acme", sample)
    assert len(parsed) == 1
    assert parsed[0]["ats_type"] == "greenhouse"
    assert parsed[0]["company"] == "acme"
    assert parsed[0]["remote"] is True
    assert parsed[0]["application_url"] == "https://boards.greenhouse.io/acme/jobs/101"
    assert "LLM" in parsed[0]["description"]


def test_parse_lever_jobs():
    sample = [
        {
            "id": "lv-1",
            "text": "Machine Learning Intern",
            "hostedUrl": "https://jobs.lever.co/beta/lv-1",
            "categories": {"location": "Bengaluru"},
            "descriptionPlain": "Work on PyTorch pipelines.",
        }
    ]
    parsed = discovery.parse_lever_jobs("beta", sample)
    assert len(parsed) == 1
    assert parsed[0]["ats_type"] == "lever"
    assert parsed[0]["location"] == "Bengaluru"
    assert parsed[0]["remote"] is False


def test_parse_ashby_jobs():
    sample = {
        "jobs": [
            {
                "id": "ab-9",
                "title": "Software Engineering Intern",
                "jobUrl": "https://jobs.ashbyhq.com/gamma/ab-9",
                "location": "Remote",
                "isRemote": True,
                "descriptionPlain": "FastAPI & React.",
            }
        ]
    }
    parsed = discovery.parse_ashby_jobs("gamma", sample)
    assert len(parsed) == 1
    assert parsed[0]["ats_type"] == "ashby"
    assert parsed[0]["remote"] is True


def test_parse_rss_and_atom():
    rss = """<?xml version="1.0" encoding="UTF-8"?>
    <rss version="2.0"><channel>
      <item>
        <title>ML Engineer Intern (Remote)</title>
        <link>https://example.com/jobs/rss-1/</link>
        <description><![CDATA[<b>Python</b> &amp; LLMs]]></description>
        <guid>rss-1</guid>
      </item>
    </channel></rss>"""
    parsed_rss = discovery.parse_rss_or_atom(rss, feed_url="https://example.com/feed.xml")
    assert len(parsed_rss) == 1
    assert parsed_rss[0]["source"] == "rss"
    assert parsed_rss[0]["remote"] is True

    atom = """<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom">
      <entry>
        <id>atom-1</id>
        <title>AI Intern</title>
        <link href="https://example.com/jobs/atom-1" />
        <summary>Transformer research role.</summary>
      </entry>
    </feed>"""
    parsed_atom = discovery.parse_rss_or_atom(atom, feed_url="https://example.com/atom.xml")
    assert len(parsed_atom) == 1
    assert parsed_atom[0]["application_url"] == "https://example.com/jobs/atom-1"


def test_save_discovered_deduplicates_normalized_urls():
    jobs = [
        {
            "source": "greenhouse",
            "ats_type": "greenhouse",
            "source_ref": "1",
            "company": "acme",
            "title": "AI Intern",
            "location": "Remote",
            "remote": True,
            "description": "LLM",
            "application_url": "https://boards.greenhouse.io/acme/jobs/1/",
        },
        {
            "source": "greenhouse",
            "ats_type": "greenhouse",
            "source_ref": "1-dup",
            "company": "acme",
            "title": "AI Intern",
            "location": "Remote",
            "remote": True,
            "description": "LLM",
            "application_url": "https://boards.greenhouse.io/acme/jobs/1",
        },
    ]
    res1 = discovery.save_discovered_opportunities(jobs)
    assert res1["stored"] == 1
    assert res1["duplicates_skipped"] == 1

    # Running again must skip the already-persisted URL
    res2 = discovery.save_discovered_opportunities(jobs[:1])
    assert res2["stored"] == 0
    assert res2["duplicates_skipped"] == 1


@pytest.mark.asyncio
async def test_playwright_fallback_rejects_linkedin():
    with pytest.raises(ValueError, match="LinkedIn"):
        await discovery.fetch_public_career_page_playwright("https://www.linkedin.com/jobs/view/12345")
