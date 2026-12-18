"""AEVRIT 3.4 Live Communication & Social Intelligence tests."""
from fastapi.testclient import TestClient

from backend.database.session import init_db
from backend.integrations.connect import registry, social
from backend.main import app


def test_whatsapp_multitype_and_status_parsing():
    payload = {
        "object": "whatsapp_business_account",
        "entry": [{
            "id": "waba_1",
            "changes": [{
                "field": "messages",
                "value": {
                    "contacts": [{"wa_id": "15551234567", "profile": {"name": "Alice"}}],
                    "messages": [
                        {"id": "m1", "from": "15551234567", "timestamp": "1", "type": "text", "text": {"body": "Hello"}},
                        {"id": "m2", "from": "15551234567", "timestamp": "2", "type": "image", "image": {"id": "img1", "mime_type": "image/jpeg", "caption": "Resume scan"}},
                        {"id": "m3", "from": "15551234567", "timestamp": "3", "type": "document", "document": {"id": "doc1", "mime_type": "application/pdf", "filename": "cv.pdf"}},
                    ],
                    "statuses": [
                        {"id": "m0", "recipient_id": "15551234567", "status": "read", "timestamp": "4"},
                    ],
                },
            }],
        }],
    }
    msgs = social.whatsapp_parse_inbound_event(payload)
    assert len(msgs) == 3
    assert msgs[0]["text"] == "Hello"
    assert msgs[1]["attachment"]["media_id"] == "img1"
    assert msgs[2]["attachment"]["filename"] == "cv.pdf"

    sts = social.whatsapp_parse_status_events(payload)
    assert len(sts) == 1
    assert sts[0]["status"] == "read"


def test_whatsapp_conversations_and_instagram_unauth_guard():
    init_db()
    social.inbound_store.save_dedup({
        "message_id": "v34_conv_1",
        "from": "919999999999",
        "profile_name": "Recruiter",
        "type": "text",
        "text": "Interview slot?",
    })
    convos = social.inbound_store.list_conversations()
    assert any(c["wa_from"] == "919999999999" for c in convos)
    msgs = social.inbound_store.get_messages("919999999999")
    assert any(m["message_id"] == "v34_conv_1" for m in msgs)

    ig_media = social.instagram_list_media()
    assert ig_media["authorized"] is False
    assert ig_media["media"] == []


def test_unified_capability_registry_and_hub_endpoints():
    init_db()
    caps = registry.build_capability_registry(sends_enabled=False, publishes_enabled=False)
    ids = {p["id"] for p in caps["platforms"]}
    assert ids == {"gmail", "calendar", "linkedin", "whatsapp", "instagram"}
    assert caps["global_gates"]["sends_enabled"] is False
    assert caps["global_gates"]["publishes_enabled"] is False

    with TestClient(app) as client:
        r_cap = client.get("/api/connect/capabilities")
        assert r_cap.status_code == 200
        assert len(r_cap.json()["platforms"]) == 5

        r_hub = client.get("/api/connect/hub/summary")
        assert r_hub.status_code == 200
        assert "counts" in r_hub.json()
        assert client.get("/api/connect/whatsapp/conversations").status_code == 200
        assert client.get("/api/connect/instagram/media").status_code == 200
