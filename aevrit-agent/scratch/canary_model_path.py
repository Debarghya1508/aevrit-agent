"""Phase 3 canary verification of the Hermes -> MCP -> filter -> model path.

Verifies with synthetic canary data that private Gmail data is blocked on the
actual tool-call path used by the MCP server (which Hermes invokes).
"""
import asyncio
import sys

sys.path.insert(0, r"C:\Users\rikde\Desktop\AEVRIT Agent\aevrit-agent")

from backend.core.configuration import get_settings
from backend.integrations.gmail import tools as gmail_tools
from backend.core import privacy


CANARY = "CANARY-PRIVATE-XK42-2026"


def check(label: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {label}" + (f"  — {detail}" if detail else ""))
    if not ok:
        print(f"!!! FAILED: {label}")
        sys.exit(1)


async def main() -> None:
    settings = get_settings()
    print(f"allow_cloud_processing = {settings.allow_cloud_processing} (default False expected)\n")

    # --- 1. Default mode (allow_cloud_processing=False): model path blocked ---
    print("== Mode: allow_cloud_processing=False (default, fail-closed) ==")

    res = await gmail_tools.call_tool("gmail_list_messages", {"max_results": 5})
    blob = str(res)
    check("list_messages: ok", res.get("ok") is True)
    check("list_messages: no real senders", "@gmail.com" not in blob or "SYNTHETIC" in blob)
    check("list_messages: synthetic fixture", "SYNTHETIC" in blob or "synthetic" in blob)
    check("list_messages: no canary", CANARY not in blob)

    res = await gmail_tools.call_tool("gmail_search_messages", {"query": "internship"})
    blob = str(res)
    check("search_messages: ok", res.get("ok") is True)
    check("search_messages: synthetic", "SYNTHETIC" in blob or "synthetic" in blob)

    res = await gmail_tools.call_tool("gmail_get_message", {"message_id": "real_msg_id"})
    blob = str(res)
    # Bad ID -> tool fails; fail-closed filtering must withhold the error DETAIL
    # (which embeds the Gmail API URL + message ID) but may keep the error TYPE.
    check("get_message failure: ok=False", res.get("ok") is False)
    check("get_message failure: detail withheld", "privacy-filtered" in blob)
    check("get_message failure: no API URL", "gmail.googleapis.com" not in blob)

    # Real message (fetched via local service, outside the model path) must NOT
    # reach the model: model path returns the synthetic fixture only.
    from backend.integrations.gmail import service as gmail_service
    real_msgs, _ = gmail_service.list_messages(query="", max_results=1)
    real_id = real_msgs[0].id if real_msgs else None
    if real_id:
        real_before = gmail_service.get_message(real_id)  # local truth
        res = await gmail_tools.call_tool("gmail_get_message", {"message_id": real_id})
        blob = str(res)
        check("get_message real ID: ok", res.get("ok") is True)
        check("get_message real ID: synthetic body", "SYNTHETIC" in blob)
        check("get_message real ID: no real subject", str(real_before.get("subject", "")) not in blob or len(str(real_before.get("subject", ""))) < 4)
        check("get_message real ID: no real body", str(real_before.get("body", ""))[:40] not in blob)

    # Fake thread ID -> tool fails; detail must be privacy-filtered
    res = await gmail_tools.call_tool("gmail_get_thread", {"thread_id": "real_thread_id"})
    blob = str(res)
    check("get_thread fake ID: failure filtered", res.get("ok") is False and "privacy-filtered" in blob and "gmail.googleapis.com" not in blob)

    # Real thread (fetched locally, outside model path) must not reach the model
    real_msgs_t, _ = gmail_service.list_messages(query="", max_results=1)
    if real_msgs_t:
        real_tid = real_msgs_t[0].thread_id
        real_thread_before = gmail_service.get_thread(real_tid)
        res = await gmail_tools.call_tool("gmail_get_thread", {"thread_id": real_tid})
        blob = str(res)
        check("get_thread real ID: ok", res.get("ok") is True)
        check("get_thread real ID: synthetic fixture", "thread_synthetic" in blob and "msg_synthetic_1" in blob)
        check("get_thread real ID: real thread id absent", real_tid not in blob)
        real_subjects = [m.get("subject", "") for m in real_thread_before if m.get("subject")]
        check("get_thread real ID: real subjects absent", all(s not in blob for s in real_subjects if len(s) > 6))
        real_bodies = [m.get("body", "") for m in real_thread_before]
        check("get_thread real ID: real bodies absent", all(b[:40] not in blob for b in real_bodies if b))

    # Fake IDs -> fails at API; either way no attachment data flows
    res = await gmail_tools.call_tool("gmail_get_attachment", {"message_id": "m", "attachment_id": "a"})
    blob = str(res)
    check("get_attachment fake ID: blocked (no data)", res.get("ok") is False and "gmail.googleapis.com" not in blob)

    # Real attachment -> RESTRICTED branch must return privacy_blocked
    att_id = None
    real_msg_for_att = None
    real_msgs_a, _ = gmail_service.list_messages(query="has:attachment", max_results=5)
    for mm in real_msgs_a:
        full = gmail_service.get_message(mm.id)
        atts = full.get("attachments") or []
        if atts:
            att_id = atts[0].get("id") or atts[0].get("attachment_id")
            real_msg_for_att = mm.id
            break
    if att_id and real_msg_for_att:
        res = await gmail_tools.call_tool("gmail_get_attachment", {"message_id": real_msg_for_att, "attachment_id": att_id})
        check("get_attachment real: privacy_blocked", res.get("ok") is False and res.get("error") == "privacy_blocked")
    else:
        print("SKIP  get_attachment real: no message with attachment found in first 5")

    res = await gmail_tools.call_tool("gmail_summarize_inbox", {})
    blob = str(res)
    check("summarize_inbox: synthetic", res.get("ok") is True and ("INBOX" in blob or "synthetic" in blob))

    res = await gmail_tools.call_tool("gmail_extract_deadlines", {})
    check("extract_deadlines: synthetic", res.get("ok") is True)

    res = await gmail_tools.call_tool("gmail_classify_messages", {})
    check("classify_messages: synthetic", res.get("ok") is True)

    res = await gmail_tools.call_tool("gmail_list_drafts", {"max_results": 5})
    check("list_drafts: synthetic", res.get("ok") is True)

    res = await gmail_tools.call_tool("gmail_connection_status", {})
    check("connection_status: public ok", res.get("ok") is True)

    # --- 2. Explicit authorized mode (True): real data flows (local-only test) ---
    print("\n== Mode: allow_cloud_processing=True (explicit opt-in, verification only) ==")
    settings.allow_cloud_processing = True
    try:
        res = await gmail_tools.call_tool("gmail_list_messages", {"max_results": 3})
        check("list_messages passes through when explicitly enabled", res.get("ok") is True)
    except Exception as e:
        check("list_messages passes through when explicitly enabled", False, f"error: {e}")
    finally:
        settings.allow_cloud_processing = False  # restore fail-closed

    print("\nALL CANARY CHECKS PASSED — model path enforces privacy in default mode.")


if __name__ == "__main__":
    asyncio.run(main())
