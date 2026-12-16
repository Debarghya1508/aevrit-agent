"""Gmail classification + deadline extraction tests (pure functions, no API)."""
from backend.integrations.gmail import service as gmail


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


def test_extract_deadlines_from_messages():
    msgs = [
        gmail.GmailMessage(id="m1", subject="Apply by Feb 20", from_addr="a@x.com", snippet="last date nears"),
        gmail.GmailMessage(id="m2", subject="Hi", from_addr="b@x.com", snippet="nothing here"),
    ]
    out = gmail.extract_deadlines(msgs)
    assert len(out) == 1
    assert out[0]["message_id"] == "m1"


def test_mime_message_structure():
    mime = gmail._mime_message("to@x.com", "Sub", "Body", thread_id="t123")
    assert mime["threadId"] == "t123"
    assert mime["raw"]
