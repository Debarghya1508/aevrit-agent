"""Knowledge requests from chat remain local and obey Nexus policy."""
import json

from sqlalchemy import select
from backend.core import agent_service, hermes_client, ollama_client
from backend.database.models import ActivityLog
from backend.database.session import init_db, session_scope
from backend.knowledge import ingest
from backend.knowledge.voice_search import knowledge_query
from backend.nexus import catalog


def test_only_explicit_bounded_knowledge_queries_match():
    assert knowledge_query('Hey AEVRIT, search my notes for voicequartzisolated') == 'voicequartzisolated'
    assert knowledge_query('search my notes for a') == ''
    assert knowledge_query('search my notes for ' + 'x' * 171) == ''
    assert knowledge_query('search my notes for cobalt and email them') == 'cobalt and email them'
    assert knowledge_query('please send an email') is None


def test_agent_knowledge_search_local_and_disabled(tmp_path, monkeypatch):
    init_db()
    doc = tmp_path / 'fixture-notes.txt'
    doc.write_text('voicequartzisolated synthetic fixture ONLY_LOCAL_CANARY', encoding='utf-8')
    ingest.index_file(doc, sensitivity='private', embedding_mode='hashed')
    def forbidden(*args, **kwargs):
        raise AssertionError('A model must not be called for local Knowledge search')
    monkeypatch.setattr(hermes_client, 'run_prompt', forbidden)
    monkeypatch.setattr(ollama_client, 'choose_chat_engine', forbidden)
    catalog.set_enabled('knowledge.search', True)
    try:
        session = agent_service.create_session()
        run = agent_service.start_run(session['id'], 'search my notes for voicequartzisolated')
        assert run['model'] == 'deterministic:knowledge'
        messages = agent_service.get_messages(session['id'])
        assert 'ONLY_LOCAL_CANARY' in messages[-1]['content']
        assert messages[-1]['meta']['knowledge_search']['sources'][0]['document_id']
        assert 'untrusted' in messages[-1]['content']
        reply = agent_service.send_message(session['id'], 'search knowledge for voicequartzisolated')
        assert 'ONLY_LOCAL_CANARY' in reply['content']
        with session_scope() as db:
            logs = db.execute(select(ActivityLog).where(ActivityLog.event == 'knowledge_search')).scalars().all()
            assert 'ONLY_LOCAL_CANARY' not in json.dumps([entry.detail for entry in logs])
            assert 'voicequartzisolated' not in json.dumps([entry.detail for entry in logs])
        catalog.set_enabled('knowledge.search', False)
        blocked = agent_service.start_run(session['id'], 'search my notes for voicequartzisolated')
        assert blocked['model'] == 'deterministic:knowledge'
        assert 'blocked or disabled' in agent_service.get_messages(session['id'])[-1]['content']
        invalid = agent_service.start_run(session['id'], 'search my notes for ' + 'x' * 171)
        assert invalid['model'] == 'deterministic:knowledge'
        assert 'between 2 and 170' in agent_service.get_messages(session['id'])[-1]['content']
    finally:
        catalog.set_enabled('knowledge.search', True)
