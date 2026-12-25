"""Synthetic provider checks for account-bound LinkedIn post review."""
import uuid

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend import main
from backend.approvals import service
from backend.database.session import init_db


@pytest.fixture
def post_client(monkeypatch):
    init_db()
    monkeypatch.setattr(main, 'PUBLISHES_ENABLED', True)
    monkeypatch.setenv("AEVRIT_APPROVAL_HMAC_KEY", "test-hmac-key-linkedin-0123456789")
    monkeypatch.setattr(
        main.runtime_config_svc,
        "get_runtime_config",
        lambda: {
            "dry_run": False,
            "daily_email_cap": 100,
            "daily_job_app_cap": 100,
            "professor_cooldown_days": 30,
            "followup_delay_days": 10,
            "effective_calendar_writes_enabled": False,
            "effective_linkedin_publishes_enabled": True,
        },
    )
    monkeypatch.setattr(main.social_connect, 'linkedin_connection_status', lambda: {
        'connected': True, 'has_publish_scope': True, 'member_urn': 'urn:li:person:synthetic',
        'account': {'name': 'Synthetic person'},
    })
    token = main._create_human_auth_session('reviewer@example.test')
    client = TestClient(main.app)
    client.cookies.set('human_session', token)
    yield client
    client.close()
    main.HUMAN_AUTH_SESSIONS.pop(token, None)


def test_post_requires_explicit_review_and_cannot_replay(post_client, monkeypatch):
    calls = []
    monkeypatch.setattr(main.social_connect, 'linkedin_create_post', lambda text, visibility, **kw: calls.append((text, visibility, kw)) or {'published': True})
    text = 'Synthetic post ' + uuid.uuid4().hex
    response = post_client.post('/api/connect/linkedin/post', json={'commentary': text, 'visibility': 'PUBLIC'})
    assert response.status_code == 200 and response.json()['published'] is False
    approval_id = response.json()['approval_id']
    assert not calls
    assert post_client.post(f'/api/approvals/{approval_id}/execute').status_code == 400
    assert post_client.post(f'/api/approvals/{approval_id}/decision', json={'decision': 'approve'}).status_code == 200
    assert post_client.post(f'/api/approvals/{approval_id}/execute').status_code == 200
    assert calls == [(text, 'PUBLIC', {'expected_member_urn': 'urn:li:person:synthetic', 'approval_id': approval_id})]
    assert post_client.post(f'/api/approvals/{approval_id}/execute').status_code in {400, 409}
    assert len(calls) == 1


def test_post_rejects_invalid_session_input_and_changed_account(post_client, monkeypatch):
    assert post_client.post('/api/connect/linkedin/post', json={'commentary': ' ', 'visibility': 'PUBLIC'}).status_code == 400
    assert post_client.post('/api/connect/linkedin/post', json={'commentary': 'x', 'visibility': 'INVALID'}).status_code == 400
    post_client.cookies.clear()
    assert post_client.post('/api/connect/linkedin/post', json={'commentary': 'x'}).status_code == 403
    token = main._create_human_auth_session('reviewer@example.test')
    post_client.cookies.set('human_session', token)
    response = post_client.post('/api/connect/linkedin/post', json={'commentary': uuid.uuid4().hex})
    approval_id = response.json()['approval_id']
    service.decide(approval_id, 'approve', actor='reviewer@example.test')
    monkeypatch.setattr(main.social_connect, 'linkedin_connection_status', lambda: {'connected': True, 'has_publish_scope': True, 'member_urn': 'urn:li:person:other'})
    assert post_client.post(f'/api/approvals/{approval_id}/execute').status_code == 409
    main.HUMAN_AUTH_SESSIONS.pop(token, None)


def test_provider_timeout_is_recorded_as_uncertain(post_client, monkeypatch):
    def timeout(*args, **kwargs):
        raise TimeoutError('synthetic timeout')
    monkeypatch.setattr(main.social_connect, 'linkedin_create_post', timeout)
    approval_id = post_client.post('/api/connect/linkedin/post', json={'commentary': uuid.uuid4().hex}).json()['approval_id']
    service.decide(approval_id, 'approve', actor='reviewer@example.test')
    assert post_client.post(f'/api/approvals/{approval_id}/execute').status_code == 502
    assert next(a for a in service.list_approvals() if a['id'] == approval_id)['status'] == 'outcome_unknown'


def test_provider_service_blocks_missing_and_tampered_approval(post_client, monkeypatch):
    from backend.integrations.connect import social
    monkeypatch.setattr(social.httpx, 'post', lambda *a, **k: pytest.fail('provider must not be called'))
    assert social.linkedin_create_post('synthetic', expected_member_urn='urn:li:person:synthetic')['blocked']
    approval_id = post_client.post('/api/connect/linkedin/post', json={'commentary': uuid.uuid4().hex}).json()['approval_id']
    service.decide(approval_id, 'approve', actor='reviewer@example.test')
    record = next(a for a in service.list_approvals() if a['id'] == approval_id)
    service.begin_execution('linkedin_post', record['payload'], approval_id=approval_id)
    result = social.linkedin_create_post('modified', expected_member_urn='urn:li:person:synthetic', approval_id=approval_id)
    assert result['blocked'] and not result['published']
