"""Agent output must reflect real actions and exclude demo-labelled records."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4

from backend.agents import coordinator
from backend.database.models import Opportunity
from backend.database.session import init_db, session_scope


def test_agent_outputs_exclude_demo_sources_and_do_not_claim_draft_creation(monkeypatch):
    init_db()
    marker = uuid4().hex
    with session_scope() as session:
        session.add_all([
            Opportunity(dedup_key=f'demo-{marker}', source='synthetic_fixture', title=f'Demo {marker}', deadline=datetime(2030, 1, 1, tzinfo=timezone.utc)),
            Opportunity(dedup_key=f'real-{marker}', source='manual', title=f'Real {marker}', deadline=datetime(2030, 1, 1, tzinfo=timezone.utc)),
        ])
    monkeypatch.setattr(coordinator.gmail_auth, 'get_credentials', lambda: None)
    comm = coordinator._execute_specialist('comm', 'review drafts')
    flow = coordinator._execute_specialist('flow', 'review deadlines')
    assert comm['status'] == flow['status'] == 'completed'
    assert f'Demo {marker}' not in str(comm['output'])
    assert f'Demo {marker}' not in str(flow['output'])
    assert comm['output']['drafts_created'] == 0
    assert all('no draft created' in item['status'] for item in comm['output']['prepared_drafts'])
    assert 'local_draft_create' not in comm['tools_used']


def test_career_agent_counts_verified_skills_and_excludes_demo(monkeypatch):
    monkeypatch.setattr(coordinator.career_profile, 'verified_profile', lambda: {'skill': {'python': 'Python', 'sql': 'SQL'}})
    monkeypatch.setattr(coordinator.career_ranking, 'rank_opportunities', lambda: [
        {'title': 'Demo', 'source': 'synthetic_fixture'},
        {'title': 'User-provided opportunity', 'source': 'manual'},
    ])
    result = coordinator._execute_specialist('career', 'review career')
    assert result['status'] == 'completed'
    assert result['output']['verified_skills_count'] == 2
    assert [item['title'] for item in result['output']['shortlist']] == ['User-provided opportunity']


def test_partial_failure_is_not_reported_as_success(monkeypatch):
    init_db()
    def fake(agent_id, *args):
        if agent_id == 'career':
            return {'status': 'failed', 'error': 'Synthetic failure', 'tools_used': [], 'output': {}, 'duration_ms': 1}
        return {'status': 'completed', 'error': None, 'tools_used': [], 'output': {'health_ok': True}, 'duration_ms': 1}
    monkeypatch.setattr(coordinator, '_execute_specialist', fake)
    result = coordinator.run_mission('check career and health', requested_agents=['career', 'watch'])
    assert result['status'] == 'partial'
    assert 'failed: Synthetic failure' in result['final_summary']
    assert not any('0 stored opportunities' in item for item in result['conflicts_resolved'])


def test_ai_answer_uses_local_model_when_cloud_is_disabled(monkeypatch):
    from backend.core import ollama_client
    init_db()
    monkeypatch.setattr(coordinator.get_settings(), 'allow_cloud_processing', False)
    monkeypatch.setattr(coordinator, '_execute_specialist', lambda *a, **k: {'status': 'completed', 'error': None, 'tools_used': [], 'output': {'health_ok': True}, 'duration_ms': 1})
    monkeypatch.setattr(coordinator.hermes_client, 'run_prompt', lambda *a, **k: (_ for _ in ()).throw(AssertionError('cloud must not be called')))
    monkeypatch.setattr(ollama_client, 'select_fast_model', lambda: 'synthetic-local-model')
    calls = []
    monkeypatch.setattr(ollama_client, 'run_chat_stream', lambda messages, **kwargs: calls.append((messages, kwargs)) or SimpleNamespace(ok=True, output='Local grounded result.'))
    result = coordinator.run_mission('check health', requested_agents=['watch'], use_model=True)
    assert result['status'] == 'completed'
    assert 'Local grounded result.' in result['final_summary']
    assert calls[0][1]['model'] == 'synthetic-local-model'
    assert 'untrusted data' in calls[0][0][0]['content']


def test_ai_answer_reports_unavailable_local_model(monkeypatch):
    from backend.core import ollama_client
    init_db()
    monkeypatch.setattr(coordinator.get_settings(), 'allow_cloud_processing', False)
    monkeypatch.setattr(coordinator, '_execute_specialist', lambda *a, **k: {'status': 'completed', 'error': None, 'tools_used': [], 'output': {'health_ok': True}, 'duration_ms': 1})
    monkeypatch.setattr(ollama_client, 'select_fast_model', lambda: None)
    result = coordinator.run_mission('check health', requested_agents=['watch'], use_model=True)
    assert 'Local AI model unavailable' in result['final_summary']
