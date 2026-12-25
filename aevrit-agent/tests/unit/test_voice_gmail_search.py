"""Mocked Gmail reads for explicit internship search; never sends mail."""
from datetime import datetime, timezone

from backend.core import agent_service, hermes_client, ollama_client
from backend.database.session import init_db
from backend.integrations.gmail import service
from backend.integrations.gmail.voice_search import is_internship_search, search_reply


def test_only_read_requests_match():
    assert is_internship_search('Find my recent internship emails.')
    assert is_internship_search('Hey AEVRIT, show internship messages')
    assert not is_internship_search('Find internship emails and send a reply')
    assert not is_internship_search('Delete my internship emails')


def test_search_uses_bounded_provider_query_and_references(monkeypatch):
    calls = []
    message = service.GmailMessage(id='123', thread_id='abc123', from_addr='synthetic@example.test',
                                   subject='Synthetic internship', internal_date=datetime(2026, 1, 1, tzinfo=timezone.utc))
    def search(query, max_results):
        calls.append((query, max_results))
        return [message], 'more'
    monkeypatch.setattr(service, 'search_messages', search)
    text, meta = search_reply()
    assert calls == [('internship newer_than:90d', 10)]
    assert 'Synthetic internship' in text and 'untrusted' in text
    assert meta['sources'][0]['source_url'] == 'https://mail.google.com/mail/u/0/#all/abc123'
    assert 'More matching messages' in text
    message.thread_id = 'bad/unsafe'
    assert search_reply()[1]['sources'][0]['source_url'] is None


def test_agent_routes_before_brief_and_reports_disconnection(monkeypatch):
    init_db()
    def forbidden(*args, **kwargs):
        raise AssertionError('model or write must not run')
    monkeypatch.setattr(ollama_client, 'choose_chat_engine', forbidden)
    monkeypatch.setattr(hermes_client, 'run_prompt', forbidden)
    monkeypatch.setattr(service, 'send_approved', forbidden)
    def disconnected(*args, **kwargs):
        raise service.GmailNotAuthorized('not connected')
    monkeypatch.setattr(service, 'search_messages', disconnected)
    session = agent_service.create_session()
    run = agent_service.start_run(session['id'], 'Find my recent internship emails')
    assert run['model'] == 'deterministic:gmail_search'
    assert 'Gmail is disconnected' in agent_service.get_messages(session['id'])[-1]['content']
    reply = agent_service.send_message(session['id'], 'Find my recent internship emails')
    assert reply['meta']['gmail_search']['status'] == 'disconnected'


def test_partial_provider_result_is_labeled(monkeypatch):
    item = service.GmailMessage(id='1', subject='Synthetic role')
    def partial(*args, **kwargs):
        raise service.GmailPartialFetchError([item], None, 1)
    monkeypatch.setattr(service, 'search_messages', partial)
    text, meta = search_reply()
    assert meta['status'] == 'partial' and 'results are partial' in text
