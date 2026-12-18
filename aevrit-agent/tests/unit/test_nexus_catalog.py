"""Synthetic tests for the small fixed NEXUS built-in catalog."""
from fastapi.testclient import TestClient
import pytest

from backend.database.session import init_db
from backend.main import app
from backend.nexus import catalog
from backend.nexus.manifest import PluginManifest
from pydantic import ValidationError


def test_catalog_metadata_and_bounded_arithmetic():
    assert {t['id'] for t in catalog.list_tools()} == {'builtin.calculator', 'builtin.datetime'}
    assert catalog.calculate('(3 + 7) / 2') == 5
    for bad in ['__import__("os")', '2**10', '1/0', '1e309', 'x', '1' * 120]:
        with pytest.raises(ValueError): catalog.calculate(bad)


def test_test_endpoint_validates_and_logs_without_arguments():
    init_db()
    with TestClient(app) as client:
        assert client.get('/api/nexus/tools').status_code == 200
        good = client.post('/api/nexus/tools/builtin.calculator/test', json={'arguments': {'expression': '13 * 3'}})
        assert good.json()['output']['result'] == 39
        assert client.post('/api/nexus/tools/builtin.calculator/test', json={'arguments': {'expression': '1', 'extra': 1}}).status_code == 400
        assert client.post('/api/nexus/tools/shell_exec/test', json={'arguments': {}}).status_code == 400
        utc = client.post('/api/nexus/tools/builtin.datetime/test', json={'arguments': {'zone': 'utc'}})
        assert utc.json()['output']['zone'] == 'utc'
        activity = client.get('/api/nexus/activity').json()['activity']
        assert any(row['detail']['status'] == 'failed' for row in activity)
        assert all('expression' not in str(row['detail']) for row in activity)


def test_plugin_manifest_validation_does_not_activate():
    manifest = {'id': 'fixture_plugin', 'name': 'Fixture', 'author': 'Test', 'version': '1.0.0',
                'description': 'Synthetic only', 'tools': [{'id': 'echo_tool', 'description': 'Echo',
                'input_schema': {'type': 'object'}, 'output_schema': {'type': 'object'}, 'side_effect': 'read_only'}]}
    assert PluginManifest.model_validate(manifest).id == 'fixture_plugin'
    with pytest.raises(ValidationError): PluginManifest.model_validate({**manifest, 'install_command': 'bad'})
    with pytest.raises(ValidationError): PluginManifest.model_validate({**manifest, 'tools': manifest['tools'] * 2})
    assert 'fixture_plugin' not in catalog.TOOLS
