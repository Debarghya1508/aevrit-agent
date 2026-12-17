"""Gmail classification, serialization, deadline extraction & local draft tests."""
import base64
from datetime import datetime, timezone

import pytest

from backend.integrations.gmail import service as gmail


@pytest.fixture(autouse=True)
def _init_db():
    from backend.database.session import init_db
    init_db()


def test_classify_recruiter():
    assert gmail.classify("hr@company.com", "Internship opportunity at Acme", "We have a role") == "recruiter"


def test_classify_deadline():
    assert gmail.classify("jobs@x.com", "Apply by March 1", "role details") == "deadline"


def test_classify_newsletter():
    assert gmail.classify("news@x.com", "Weekly update", "unsubscribe here") == "newsletter"


def test_classify_other():
    assert gmail.classify("friend@gmail.com", "Dinner plans?", "see you at 8") == "other"


def test_classify_priority_order_recruiter_over_other():
    # "internship" matches recruiter first
    assert gmail.classify(None, "Internship deadline Friday", None) == "recruiter"


def test_parse_unescapes_html_and_serializes_date_and_category():
    raw = {
        "id": "m_html",
        "threadId": "t_html",
        "internalDate": "1760000000000",
        "labelIds": ["INBOX", "UNREAD"],
        "snippet": "We&#39;re hiring &amp; interviewing!",
        "payload": {
            "headers": [
                {"name": "From", "value": "Acme &amp; Co &lt;hr@acme.test&gt;"},
                {"name": "Subject", "value": "Software Engineer Internship &#39;27"},
            ],
            "parts": [],
        },
    }
    parsed = gmail._parse_message(raw)
    assert parsed.snippet == "We're hiring & interviewing!"
    assert parsed.subject == "Software Engineer Internship '27"
    serialized = gmail.serialize_message(parsed)
    assert serialized["date"] is not None and serialized["date"].startswith("2025-")
    assert serialized["category"] == "recruiter"
    assert serialized["from_addr"] == "Acme & Co <hr@acme.test>"


def test_extract_deadlines_from_messages():
    dt = datetime(2026, 3, 1, 12, 0, tzinfo=timezone.utc)
    msgs = [
        gmail.GmailMessage(
            id="m1", thread_id="t1", subject="Apply by Feb 20",
            from_addr="a@x.com", snippet="last date nears", internal_date=dt,
        ),
        gmail.GmailMessage(id="m2", thread_id="t2", subject="Hi", from_addr="b@x.com", snippet="nothing here"),
    ]
    out = gmail.extract_deadlines(msgs)
    assert len(out) == 1
    assert out[0]["message_id"] == "m1"
    assert out[0]["thread_id"] == "t1"
    assert out[0]["date"] == dt.isoformat()
    assert out[0]["keyword"] == "apply by"


def test_get_thread_include_body(monkeypatch):
    encoded_body = base64.urlsafe_b64encode(b"Full synthetic email body here.").decode("ascii")

    class _MockThreads:
        def get(self, userId, id, format):
            assert format == "full"
            return type("Exec", (), {
                "execute": lambda self: {
                    "messages": [{
                        "id": "m10",
                        "threadId": id,
                        "internalDate": "1760000000000",
                        "labelIds": ["INBOX"],
                        "snippet": "Full synthetic...",
                        "payload": {
                            "headers": [
                                {"name": "From", "value": "recruiter@synth.test"},
                                {"name": "Subject", "value": "Internship Role"},
                            ],
                            "mimeType": "text/plain",
                            "body": {"data": encoded_body},
                        },
                    }]
                }
            })()

    class _MockUsers:
        def threads(self):
            return _MockThreads()

    class _MockSvc:
        def users(self):
            return _MockUsers()

    monkeypatch.setattr(gmail, "_service", lambda: _MockSvc())
    msgs = gmail.get_thread("t_body", include_body=True)
    assert len(msgs) == 1
    assert msgs[0]["body"] == "Full synthetic email body here."
    assert msgs[0]["category"] == "recruiter"
    assert msgs[0]["date"] is not None


def test_local_draft_crud_and_mocked_push_to_gmail(monkeypatch):
    created = gmail.local_draft_create(
        to="recruiter@synth.test",
        subject="Re: Internship",
        body="SYNTHETIC TEST DRAFT",
        thread_id="t99",
        source_message_id="m99",
    )
    did = created["id"]
    assert created["is_gmail_draft"] is False

    listed = gmail.local_draft_list()
    assert any(d["id"] == did and d["is_gmail_draft"] is False for d in listed)

    updated = gmail.local_draft_update(did, body="SYNTHETIC TEST DRAFT [edited]")
    assert updated is not None
    assert updated["body"] == "SYNTHETIC TEST DRAFT [edited]"
    assert updated["is_gmail_draft"] is False

    calls = []
    monkeypatch.setattr(
        gmail,
        "create_draft",
        lambda to, subject, body, thread_id=None: (
            calls.append((to, subject, body, thread_id))
            or {"draft_id": "gd_mock_1", "message_id": "gm_1", "thread_id": thread_id}
        ),
    )
    pushed = gmail.local_draft_push_to_gmail(did)
    assert pushed == {"pushed": True, "draft_id": "gd_mock_1", "message_id": "gm_1", "thread_id": "t99"}
    assert len(calls) == 1

    fetched = gmail.local_draft_get(did)
    assert fetched is not None
    assert fetched["is_gmail_draft"] is True
    assert fetched["gmail_draft_id"] == "gd_mock_1"

    # Second push is idempotent and does not hit Gmail again
    pushed_again = gmail.local_draft_push_to_gmail(did)
    assert pushed_again == {"already_pushed": True, "draft_id": "gd_mock_1"}
    assert len(calls) == 1

    assert gmail.local_draft_delete(did) is True
    assert gmail.local_draft_get(did) is None


def test_mime_message_structure():
    mime = gmail._mime_message("to@x.com", "Sub", "Body", thread_id="t123")
    assert mime["threadId"] == "t123"
    assert mime["raw"]
