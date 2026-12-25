"""Retired routes stay inaccessible while existing local records remain intact."""
from fastapi.testclient import TestClient
from backend import main
from backend.brief.tool import build_brief, render_brief_text
from backend.comm.intelligence import unified_comm_overview
from backend.database.models import ConnectDraft
from backend.database.session import init_db, session_scope
from backend.integrations.connect import social


def test_retired_routes_and_preserved_records(monkeypatch):
    init_db()
    with session_scope() as session:
        session.add(ConnectDraft(id='retirement-fixture', platform='whatsapp', contact='fixture', body='private fixture', tone='concise'))
    social.inbound_store.save_dedup({'message_id': 'retirement-fixture', 'wa_from': '1000', 'body': 'private fixture'})
    monkeypatch.setattr(main, 'SENDS_ENABLED', True)
    with TestClient(main.app) as client:
        for method, path in [('get', '/api/connect/whatsapp/auth/status'), ('get', '/api/connect/whatsapp/webhook'),
                             ('post', '/api/connect/whatsapp/webhook'), ('post', '/api/connect/whatsapp/send'),
                             ('get', '/api/connect/whatsapp/drafts'), ('get', '/api/connect/whatsapp/inbound')]:
            assert getattr(client, method)(path).status_code in {404, 405}
        assert 'whatsapp' not in client.get('/api/integrations').json()
        assert 'whatsapp' not in {item['id'] for item in client.get('/api/connect/capabilities').json()['platforms']}
    assert 'whatsapp' not in build_brief(['whatsapp'])['sections']
    assert 'WHATSAPP' not in render_brief_text(build_brief(['calendar']))
    assert all(row['platform'] != 'whatsapp' for row in unified_comm_overview()['items'])
    with session_scope() as session:
        assert session.get(ConnectDraft, 'retirement-fixture') is not None
    assert any(row['message_id'] == 'retirement-fixture' for row in social.inbound_store.recent())
