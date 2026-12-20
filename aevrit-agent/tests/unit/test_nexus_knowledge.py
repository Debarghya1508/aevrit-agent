"""Isolated Knowledge vertical slice; no production index or model calls."""
import json
from pathlib import Path
import subprocess
import sys
import time

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from backend.database.models import ActivityLog
from backend.database.session import init_db, session_scope
from backend.knowledge import ingest, retriever
from backend.main import app
from backend.nexus import catalog


@pytest.fixture
def indexed_document(tmp_path: Path, monkeypatch):
    init_db()
    doc = tmp_path / 'synthetic-knowledge.md'
    doc.write_text('# Synthetic\n\nCobaltquartz retrieval uses hybrid indexing. CANARY_PRIVATE_FIXTURE.', encoding='utf-8')
    ingest.index_file(doc, sensitivity='private', embedding_mode='hashed')
    monkeypatch.setattr(retriever, 'embed_text_with_model', lambda *a, **k: (_ for _ in ()).throw(AssertionError('model must not run')))
    yield doc
    catalog.set_enabled('knowledge.search', True)


def test_private_search_prime_mission_and_metadata_only(indexed_document, monkeypatch):
    from backend.core import hermes_client
    from backend.core.configuration import get_settings
    def cloud_forbidden(*args, **kwargs):
        raise AssertionError('Cloud model invocation forbidden for this search')
    monkeypatch.setattr(hermes_client, 'run_prompt', cloud_forbidden)
    monkeypatch.setattr(hermes_client, 'run_prompt_stream', cloud_forbidden)
    monkeypatch.setattr(get_settings(), 'allow_cloud_processing', True)
    with TestClient(app) as client:
        query = {'arguments': {'query': 'cobaltquartz', 'limit': 3}}
        direct = client.post('/api/nexus/knowledge/search', json=query)
        assert direct.status_code == 200
        assert 'CANARY_PRIVATE_FIXTURE' in direct.json()['results'][0]['content']
        prime = client.post('/api/nexus/prime/routine', json={'command': 'search knowledge for cobaltquartz'})
        assert prime.status_code == 200
        assert prime.json()['model_processing'] == 'none'
        assert prime.json()['results'][0]['doc_id'] == direct.json()['results'][0]['doc_id']
        mission = client.post('/api/tasks/plans', json={'goal': 'nexus knowledge: cobaltquartz', 'planning_mode': 'deterministic', 'background': False})
        assert mission.status_code == 200
        steps = mission.json()['steps']
        assert steps[0]['tool_name'] == 'knowledge.search'
        assert steps[0]['status'] == 'succeeded'
        assert steps[0]['deliverable']['results'][0]['doc_id'] == direct.json()['results'][0]['doc_id']
        assert mission.json()['checkpoint_seq'] >= 1
        with session_scope() as session:
            logs = session.execute(select(ActivityLog).where(ActivityLog.event == 'knowledge_search')).scalars().all()
            assert {entry.detail['component'] for entry in logs} >= {'studio', 'prime', 'mission'}
            assert 'CANARY_PRIVATE_FIXTURE' not in json.dumps([entry.detail for entry in logs])
            assert 'cobaltquartz' not in json.dumps([entry.detail for entry in logs])


def test_invalid_unauthorized_and_disabled_paths(indexed_document, monkeypatch):
    with pytest.raises(PermissionError):
        catalog._knowledge_dispatch({'query': 'cobaltquartz'}, 'untrusted')
    monkeypatch.setattr('backend.agents.registry.is_tool_permitted', lambda agent, tool: False)
    with pytest.raises(PermissionError):
        catalog.prime_knowledge_search({'query': 'cobaltquartz'})
    monkeypatch.undo()
    with TestClient(app) as client:
        assert client.post('/api/nexus/knowledge/search', json={'arguments': {'query': 'x', 'limit': 100}}).status_code == 400
        assert client.post('/api/nexus/tools/knowledge.search/test', json={'arguments': {'query': 'cobaltquartz'}}).status_code == 400
        catalog.set_enabled('knowledge.search', False)
        assert client.post('/api/nexus/prime/routine', json={'command': 'search knowledge for cobaltquartz'}).status_code == 403
        mission = client.post('/api/tasks/plans', json={'goal': 'nexus knowledge: cobaltquartz', 'planning_mode': 'deterministic', 'background': False}).json()
        assert mission['steps'][0]['status'] != 'succeeded'
        assert 'disabled' in (mission['steps'][0]['error'] or '').lower()
        code = "from backend.nexus.catalog import list_tools; print(next(x['enabled'] for x in list_tools() if x['id']=='knowledge.search'))"
        assert subprocess.check_output([sys.executable, '-c', code], text=True, timeout=15).strip() == 'False'
        catalog.set_enabled('knowledge.search', True)
        assert subprocess.check_output([sys.executable, '-c', code], text=True, timeout=15).strip() == 'True'


def test_restricted_documents_are_not_returned(indexed_document, tmp_path):
    restricted = tmp_path / 'synthetic-restricted.md'
    restricted.write_text('Cobaltquartz RESTRICTED_FIXTURE_ONLY', encoding='utf-8')
    ingest.index_file(restricted, sensitivity='restricted', embedding_mode='hashed')
    response = catalog.studio_knowledge_search({'query': 'cobaltquartz', 'limit': 5})
    assert all(item['sensitivity'] != 'restricted' for item in response['results'])
    assert 'RESTRICTED_FIXTURE_ONLY' not in json.dumps(response)


def test_restricted_hits_do_not_displace_permitted_results(indexed_document, tmp_path):
    # More than the retriever's FTS candidate cap, deliberately indexed before
    # the permitted hit for this unique term.
    for number in range(65):
        document = tmp_path / f'restricted-{number}.txt'
        document.write_text('zirconquery zirconquery zirconquery restricted-only', encoding='utf-8')
        ingest.index_file(document, sensitivity='restricted', embedding_mode='hashed')
    permitted = tmp_path / 'permitted.txt'
    permitted.write_text('zirconquery permitted-source', encoding='utf-8')
    ingest.index_file(permitted, sensitivity='private', embedding_mode='hashed')

    response = catalog.studio_knowledge_search({'query': 'zirconquery', 'limit': 1})
    assert len(response['results']) == 1
    assert 'permitted-source' in response['results'][0]['content']
    assert response['results'][0]['sensitivity'] == 'private'
    assert 'restricted-only' not in json.dumps(response)


def test_disable_across_processes_preserves_admitted_work(indexed_document, tmp_path):
    """A committed disable blocks later admissions, not already-running work."""
    started = tmp_path / 'started'
    release = tmp_path / 'release'
    code = '''
import sys, time
from pathlib import Path
from backend.knowledge import retriever
from backend.nexus import catalog
started, release = map(Path, sys.argv[1:])
def search(*args, **kwargs):
    started.write_text('admitted')
    deadline = time.monotonic() + 15
    while not release.exists() and time.monotonic() < deadline:
        time.sleep(0.02)
    if not release.exists():
        raise RuntimeError('test release timed out')
    return {'results': []}
retriever.hybrid_search = search
result = catalog.prime_knowledge_search({'query': 'synthetic'})
print(result['tool_id'])
'''
    child = subprocess.Popen([sys.executable, '-c', code, str(started), str(release)],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 15
        while not started.exists() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert started.exists(), 'Child did not reach the admitted operation'
        catalog.set_enabled('knowledge.search', False)
        with pytest.raises(PermissionError, match='disabled'):
            catalog.studio_knowledge_search({'query': 'synthetic'})
        release.write_text('continue', encoding='utf-8')
        stdout, stderr = child.communicate(timeout=15)
        assert child.returncode == 0, stderr
        assert stdout.strip() == 'knowledge.search'
    finally:
        release.touch()
        if child.poll() is None:
            child.kill()
            child.communicate()
