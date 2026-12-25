"""Gmail API service — read, search, classify, draft; sending only via approval gate."""
import base64
import html
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from googleapiclient.discovery import build
from google_auth_httplib2 import AuthorizedHttp
import httplib2

from backend.integrations.gmail import auth

from backend.database.session import session_scope
from backend.database.models import LocalDraft


class GmailNotAuthorized(Exception):
    pass


class GmailPartialFetchError(Exception):
    """Some message metadata could not be retrieved; results are incomplete."""

    def __init__(self, messages: list, next_page_token: str | None, failed_count: int):
        super().__init__("Some Gmail message metadata could not be retrieved. Please retry.")
        self.messages = messages
        self.next_page_token = next_page_token
        self.failed_count = failed_count


@dataclass
class GmailMessage:
    id: str
    thread_id: str = ""
    from_addr: str | None = None
    to: str | None = None
    subject: str | None = None
    snippet: str | None = None
    internal_date: datetime | None = None
    labels: list[str] = field(default_factory=list)
    has_attachments: bool = False


def _service():
    creds = auth.get_credentials()
    if creds is None:
        raise GmailNotAuthorized("Gmail is not authorized. Complete the OAuth flow first.")
    return build("gmail", "v1", http=AuthorizedHttp(creds, http=httplib2.Http(timeout=10)), cache_discovery=False)


def connection_status() -> dict[str, Any]:
    creds = auth.get_credentials()
    if creds is None:
        return {"connected": False, "reason": "not_authorized"}
    try:
        svc = _service()
        profile = svc.users().getProfile(userId="me").execute()
        required_scopes = set(auth._settings().gmail_scope_list)
        granted_scopes = set(creds.scopes or [])
        missing_scopes = required_scopes - granted_scopes
        return {
            "connected": True,
            "email": profile.get("emailAddress"),
            "messages_total": profile.get("messagesTotal"),
            "threads_total": profile.get("threadsTotal"),
            "scopes": creds.scopes,
            "required_scopes": auth._settings().gmail_scope_list,
            "missing_scopes": sorted(missing_scopes),
            "scope_upgrade_needed": len(missing_scopes) > 0,
        }
    except Exception as e:
        return {"connected": False, "reason": f"error: {e}"}


def _parse_message(msg: dict) -> GmailMessage:
    headers = {h["name"].lower(): h["value"] for h in msg.get("payload", {}).get("headers", [])}
    internal_ms = msg.get("internalDate")
    received = datetime.fromtimestamp(int(internal_ms) / 1000, tz=timezone.utc) if internal_ms else None
    return GmailMessage(
        id=msg["id"],
        thread_id=msg.get("threadId", ""),
        from_addr=html.unescape(headers.get("from") or ""),
        to=html.unescape(headers.get("to") or ""),
        subject=html.unescape(headers.get("subject") or ""),
        snippet=html.unescape(msg.get("snippet") or ""),
        internal_date=received,
        labels=msg.get("labelIds", []),
        has_attachments=any(p.get("filename") for p in msg.get("payload", {}).get("parts", [])),
    )


def serialize_message(m: GmailMessage, body: str | None = None,
                      attachments: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Frontend-friendly shape: includes ISO `date` and local category."""
    return {
        "id": m.id,
        "thread_id": m.thread_id,
        "from": m.from_addr,
        "from_addr": m.from_addr,
        "to": m.to,
        "subject": m.subject,
        "snippet": m.snippet,
        "date": m.internal_date.isoformat() if m.internal_date else None,
        "labels": m.labels,
        "category": classify(m.from_addr, m.subject, m.snippet),
        "has_attachments": m.has_attachments,
        "body": body,
        "attachments": attachments,
    }


def list_messages(query: str = "", max_results: int = 25, label: str | None = None,
                  page_token: str | None = None) -> tuple[list[GmailMessage], str | None]:
    """List messages with pagination. Returns (messages, next_page_token)."""
    svc = _service()
    kwargs: dict[str, Any] = {"userId": "me", "maxResults": min(max_results, 100)}
    if query:
        kwargs["q"] = query
    if label:
        kwargs["labelIds"] = [label]
    if page_token:
        kwargs["pageToken"] = page_token
    resp = svc.users().messages().list(**kwargs).execute()

    messages_items = resp.get("messages", [])
    if not messages_items:
        return [], resp.get("nextPageToken")

    # Batch fetch all message metadata in one request
    out: list[GmailMessage] = []
    failed: list[str] = []
    # The discovery document supplies Gmail's API-specific batch endpoint.
    # The library's generic BatchHttpRequest default is no longer supported.
    batch = svc.new_batch_http_request()

    def callback(request_id, response, exception):
        if exception is not None:
            failed.append(str(request_id))
            return
        try:
            out.append(_parse_message(response))
        except (KeyError, TypeError, ValueError):
            failed.append(str(request_id))

    for item in messages_items:
        batch.add(svc.users().messages().get(userId="me", id=item["id"], format="metadata"), callback=callback)
    batch.execute(http=getattr(svc, "_http", None))
    if failed:
        raise GmailPartialFetchError(out, resp.get("nextPageToken"), len(failed))

    return out, resp.get("nextPageToken")


def search_messages(query: str, max_results: int = 25, page_token: str | None = None) -> tuple[list[GmailMessage], str | None]:
    return list_messages(query=query, max_results=max_results, page_token=page_token)


def get_message(message_id: str) -> dict[str, Any]:
    svc = _service()
    msg = svc.users().messages().get(userId="me", id=message_id, format="full").execute()
    parsed = _parse_message(msg)
    return serialize_message(parsed, body=_extract_body(msg), attachments=_list_attachments(msg))


def _extract_body(msg: dict) -> str | None:
    payload = msg.get("payload", {})

    def walk(part: dict) -> str | None:
        if part.get("mimeType") == "text/plain" and part.get("body", {}).get("data"):
            return base64.urlsafe_b64decode(part["body"]["data"]).decode("utf-8", errors="replace")
        for child in part.get("parts", []) or []:
            found = walk(child)
            if found:
                return found
        return None

    body = walk(payload)
    if body is None and payload.get("body", {}).get("data"):
        body = base64.urlsafe_b64decode(payload["body"]["data"]).decode("utf-8", errors="replace")
    return body


def _list_attachments(msg: dict) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []

    def walk(part: dict) -> None:
        if part.get("filename") and part.get("body", {}).get("attachmentId"):
            out.append({
                "filename": part["filename"],
                "mime_type": part.get("mimeType"),
                "size": part["body"].get("size"),
                "attachment_id": part["body"]["attachmentId"],
            })
        for child in part.get("parts", []) or []:
            walk(child)

    walk(msg.get("payload", {}))
    return out


def get_attachment(message_id: str, attachment_id: str) -> dict[str, Any]:
    svc = _service()
    att = svc.users().messages().attachments().get(
        userId="me", messageId=message_id, id=attachment_id).execute()
    data = base64.urlsafe_b64decode(att["data"])
    return {"data": base64.b64encode(data).decode("ascii"), "size": att.get("size")}


def get_thread(thread_id: str, include_body: bool = False) -> list[dict[str, Any]]:
    """Return serialized thread messages. With include_body=True, fetch full
    bodies (one extra API call per message) for the thread view."""
    svc = _service()
    fmt = "full" if include_body else "metadata"
    thread = svc.users().threads().get(userId="me", id=thread_id, format=fmt).execute()
    out: list[dict[str, Any]] = []
    for x in thread.get("messages", []):
        parsed = _parse_message(x)
        body = _extract_body(x) if include_body else None
        atts = _list_attachments(x) if include_body else None
        out.append(serialize_message(parsed, body=body, attachments=atts))
    return out


CATEGORY_KEYWORDS = {
    "recruiter": ["recruiter", "talent acquisition", "hiring", "opportunity", "internship", "position", "role"],
    "interview": ["interview", "screening", "coding round", "technical round", "shortlisted"],
    "deadline": ["deadline", "apply by", "last date", "closes on", "due by", "apply before"],
    "newsletter": ["newsletter", "digest", "unsubscribe", "weekly update", "mailing list"],
    "professor": ["professor", "research group", "phd opening", "research intern", "prospective student"],
}


def classify(from_addr: str | None, subject: str | None, snippet: str | None) -> str:
    """Subject is the strongest signal; then from+subject+snippet. Within a
    signal, CATEGORY_KEYWORDS order decides (recruiter before deadline)."""
    subject_l = (subject or "").lower()
    text = f"{from_addr or ''} {subject_l} {(snippet or '').lower()}"
    for keywords in (subject_l, text):
        for category, kws in CATEGORY_KEYWORDS.items():
            if any(k in keywords for k in kws):
                return category
    return "other"


def summarize_inbox(max_results: int = 10) -> dict[str, Any]:
    messages, _ = list_messages(max_results=max_results)
    categories: dict[str, int] = {}
    for m in messages:
        cat = classify(m.from_addr, m.subject, m.snippet)
        categories[cat] = categories.get(cat, 0) + 1
    return {
        "total_listed": len(messages),
        "categories": categories,
        "top": [
            {"from": m.from_addr, "subject": m.subject,
             "date": m.internal_date.isoformat() if m.internal_date else None}
            for m in messages[:5]
        ],
    }


def extract_deadlines(messages: list[GmailMessage] | None = None) -> list[dict[str, Any]]:
    if messages is None:
        try:
            messages = list_messages(query='deadline OR "apply by" OR "last date"', max_results=25)[0]
        except GmailPartialFetchError as e:
            if not e.messages:
                raise
            messages = e.messages
    out: list[dict[str, Any]] = []
    for m in messages:
        text = f"{m.subject or ''} {m.snippet or ''}"
        lowered = text.lower()
        for kw in CATEGORY_KEYWORDS["deadline"]:
            idx = lowered.find(kw)
            if idx >= 0:
                out.append({
                    "message_id": m.id, "thread_id": m.thread_id,
                    "subject": m.subject, "from": m.from_addr,
                    "date": m.internal_date.isoformat() if m.internal_date else None,
                    "keyword": kw,
                    "context": text[max(0, idx - 40): idx + 80].strip(),
                })
                break
    return out


def create_draft(to: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, Any]:
    svc = _service()
    draft = svc.users().drafts().create(
        userId="me", body={"message": _mime_message(to, subject, body, thread_id)}
    ).execute()
    return {"draft_id": draft["id"], "message_id": draft["message"]["id"],
            "thread_id": draft["message"].get("threadId")}


def list_drafts(max_results: int = 25) -> list[dict[str, Any]]:
    svc = _service()
    resp = svc.users().drafts().list(userId="me", maxResults=max_results).execute()
    out: list[dict[str, Any]] = []
    for d in resp.get("drafts", []):
        meta = svc.users().messages().get(userId="me", id=d["message"]["id"], format="metadata").execute()
        parsed = _parse_message(meta)
        out.append({
            "draft_id": d["id"], "message_id": parsed.id, "to": parsed.to,
            "subject": parsed.subject,
            "date": parsed.internal_date.isoformat() if parsed.internal_date else None,
        })
    return out


def prepare_reply(message_id: str) -> dict[str, Any]:
    svc = _service()
    msg = svc.users().messages().get(userId="me", id=message_id, format="metadata").execute()
    parsed = _parse_message(msg)
    subject = parsed.subject or ""
    if not subject.lower().startswith("re:"):
        subject = f"Re: {subject}"
    return {
        "original_message_id": message_id,
        "thread_id": parsed.thread_id,
        "to": parsed.from_addr,
        "suggested_subject": subject,
        "suggested_body": (
            f"\n\n---\nOn {parsed.internal_date}, {parsed.from_addr} wrote:\n> {(parsed.snippet or '')[:300]}"
        ),
    }


def _mime_message(to: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, Any]:
    from email.mime.text import MIMEText
    mime = MIMEText(body, "plain", "utf-8")
    mime["To"] = to
    mime["Subject"] = subject
    raw = base64.urlsafe_b64encode(mime.as_bytes()).decode("ascii")
    out: dict[str, Any] = {"raw": raw}
    if thread_id:
        out["threadId"] = thread_id
    return out


def send_approved(to: str, subject: str, body: str, thread_id: str | None = None) -> dict[str, Any]:
    """Send ONLY via the approval service. Never exposed as a direct model tool."""
    svc = _service()
    sent = svc.users().messages().send(userId="me", body=_mime_message(to, subject, body, thread_id)).execute()
    return {"sent_message_id": sent["id"], "thread_id": sent.get("threadId")}


# =====================================================================
# Local Drafts (saved in AEVRIT SQLite — not Gmail drafts)
# =====================================================================

def local_draft_create(
    to: str, subject: str, body: str, thread_id: str | None = None,
    source_message_id: str | None = None
) -> dict[str, Any]:
    """Create a local draft (private to AEVRIT, no Gmail API call)."""
    with session_scope() as session:
        draft = LocalDraft(
            to=to, subject=subject, body=body, thread_id=thread_id,
            source_message_id=source_message_id
        )
        session.add(draft)
        session.flush()
        return {"id": draft.id, "to": draft.to, "subject": draft.subject,
                "body": draft.body, "thread_id": draft.thread_id,
                "source_message_id": draft.source_message_id,
                "is_gmail_draft": False, "created_at": draft.created_at.isoformat()}


def local_draft_list() -> list[dict[str, Any]]:
    with session_scope() as session:
        drafts = session.query(LocalDraft).order_by(LocalDraft.updated_at.desc()).all()
        return [{"id": d.id, "to": d.to, "subject": d.subject, "body": d.body,
                 "thread_id": d.thread_id, "source_message_id": d.source_message_id,
                 "is_gmail_draft": d.is_gmail_draft, "gmail_draft_id": d.gmail_draft_id,
                 "created_at": d.created_at.isoformat() if d.created_at else None,
                 "updated_at": d.updated_at.isoformat() if d.updated_at else None} for d in drafts]


def local_draft_get(draft_id: int) -> dict[str, Any] | None:
    with session_scope() as session:
        d = session.get(LocalDraft, draft_id)
        if not d:
            return None
        return {"id": d.id, "to": d.to, "subject": d.subject, "body": d.body,
                "thread_id": d.thread_id, "source_message_id": d.source_message_id,
                "is_gmail_draft": d.is_gmail_draft, "gmail_draft_id": d.gmail_draft_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "updated_at": d.updated_at.isoformat() if d.updated_at else None}


def local_draft_update(draft_id: int, **fields) -> dict[str, Any] | None:
    with session_scope() as session:
        d = session.get(LocalDraft, draft_id)
        if not d:
            return None
        for k, v in fields.items():
            if hasattr(d, k) and k not in ("id", "created_at"):
                setattr(d, k, v)
        session.flush()
        return {"id": d.id, "to": d.to, "subject": d.subject, "body": d.body,
                "thread_id": d.thread_id, "source_message_id": d.source_message_id,
                "is_gmail_draft": d.is_gmail_draft, "gmail_draft_id": d.gmail_draft_id,
                "created_at": d.created_at.isoformat() if d.created_at else None,
                "updated_at": d.updated_at.isoformat() if d.updated_at else None}


def local_draft_delete(draft_id: int) -> bool:
    with session_scope() as session:
        d = session.get(LocalDraft, draft_id)
        if not d:
            return False
        session.delete(d)
        return True


def local_draft_push_to_gmail(draft_id: int) -> dict[str, Any] | None:
    """Push a local draft to Gmail as a real Gmail draft."""
    with session_scope() as session:
        d = session.get(LocalDraft, draft_id)
        if not d:
            return None
        if d.is_gmail_draft and d.gmail_draft_id:
            return {"already_pushed": True, "draft_id": d.gmail_draft_id}
        gmail_result = create_draft(d.to, d.subject, d.body, d.thread_id)
        d.is_gmail_draft = True
        d.gmail_draft_id = gmail_result["draft_id"]
        session.flush()
        return {"pushed": True, **gmail_result}
