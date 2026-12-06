"""Live configured catalogs affect native routing once; frozen replays never rediscover."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
import urllib.request

import pytest

from agent.model_inventory import snapshot_configured_routes
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import verified_bound_specialist
from tests.plugins.mission_control.test_joint_selection import host_snapshot
from tests.plugins.mission_control.test_worker_outcomes import outcome_profile as fixture_base


@contextmanager
def catalog_server(*, forward=None):
    state = {'auth': [], 'models': ['small', 'large', 'child-model'], 'requests': [],
             'status': 200, 'remote': False, 'cloud_stub': False}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            return

        def send_json(self, status, value):
            body = json.dumps(value).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            state['requests'].append(self.path)
            state['auth'].append(self.headers.get('Authorization'))
            if state.get('catalog_barrier') is not None:
                state['catalog_barrier'].wait(timeout=10)
            self.send_json(state['status'], {'models': [{'name': name} for name in state['models']]})

        def do_POST(self):
            body = self.rfile.read(int(self.headers.get('Content-Length', 0)))
            state['requests'].append(self.path)
            state['auth'].append(self.headers.get('Authorization'))
            if self.path == '/api/show':
                return self.send_json(200, {'capabilities': ['completion', 'tools'],
                    'model_info': {'general.architecture': 'fixture', 'fixture.context_length': 64000},
                    'parameters': 'num_ctx 32000',
                    **({'modelfile': 'FROM fixture', 'details': {'format': 'gguf'}}
                       if not state['cloud_stub'] else {}),
                    **({'remote_host': 'fixture-cloud'} if state['remote'] else {})})
            request = urllib.request.Request(forward + '/chat/completions', data=body,
                                             headers={'Content-Type': 'application/json', 'Authorization': 'Bearer fixture-key'})
            with urllib.request.urlopen(request, timeout=10) as response:
                content = response.read()
                self.send_response(200)
                self.send_header('Content-Type', response.headers['Content-Type'])
                self.send_header('Content-Length', str(len(content)))
                self.end_headers()
                self.wfile.write(content)

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f'http://127.0.0.1:{server.server_port}/v1', state
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def inventory_profile(tmp_path, monkeypatch):
    profile = fixture_base.__wrapped__(tmp_path, monkeypatch)
    home, _, _, config = profile
    settings = config['delegation']['backends']['nara-measured']
    settings['inventory'] = {'version': 1, 'timeout_seconds': .5}
    with catalog_server() as (url, state):
        for route in settings['routes']:
            route.update(base_url=url, catalog='ollama', api_key='fixture-secret')
        (home / 'config.yaml').write_text(json.dumps(config))
        yield profile, state


def prepare(profile, call):
    _, _, hook, config = profile
    env, caps = host_snapshot()
    result = hook(tool_name='delegate_task', session_id='parent', tool_call_id=call,
        execution_environment=env, execution_capabilities=caps,
        args={'tasks': [{'goal': 'analise planilha e dashboard', 'context': 'public input'}]})
    assert result['action'] == 'modify', result
    task = {**result['args']['tasks'][0], 'index': 0}
    route = MeasuredDelegationProvider().route_task(task, config['delegation'])
    return task, route, verified_bound_specialist(task['delegation_binding'], task)


def test_removed_model_changes_new_choice_but_frozen_replay_never_queries(inventory_profile):
    profile, state = inventory_profile
    first, route, frozen = prepare(profile, 'first')
    assert route['model'] == 'small'
    row = frozen['model_inventory']['routes'][0]
    assert row['listed'] and row['installed'] and row['reachable'] and row['execution_verified'] is None
    assert row['metadata']['capabilities']['context_window'] == 32000
    assert 'fixture-secret' not in json.dumps(frozen)
    state['models'] = ['large']
    before = list(state['requests'])
    replay, replay_route, _ = prepare(profile, 'first')
    assert replay == first and replay_route == route and state['requests'] == before
    _, next_route, fresh = prepare(profile, 'next')
    assert next_route['model'] == 'large'
    assert fresh['model_inventory']['routes'][0]['listed'] is False
    assert fresh['model_inventory']['routes'][0]['eligible'] is False


def test_unsupported_catalog_stays_unknown_without_blocking_valid_route(inventory_profile):
    profile, state = inventory_profile
    state['status'] = 404
    _, route, bound = prepare(profile, 'no-catalog')
    assert route['model'] == 'small'
    assert all(row['listed'] is None and row['eligible'] for row in bound['model_inventory']['routes'])


def test_cloud_stub_is_listed_but_not_installed(inventory_profile):
    profile, state = inventory_profile
    state['remote'] = True
    _, _, bound = prepare(profile, 'cloud-stub')
    assert all(row['listed'] and row['installed'] is False for row in bound['model_inventory']['routes'])


@pytest.mark.parametrize('model, expected_remote', [
    ('gpt-oss:120b-cloud', True), ('glm-5.4:cloud', True), ('unknown-alias', None),
])
def test_cloud_stub_without_remote_fields_is_excluded_from_local_routes(model, expected_remote):
    from plugins.mission_control.model_inventory import inventory_pool
    from plugins.mission_control.specialists import ModelCandidate

    with catalog_server() as (url, state):
        state['models'] = [model]
        state['cloud_stub'] = True
        route = {'provider': 'custom', 'model': model, 'base_url': url, 'catalog': 'ollama'}
        snapshot = snapshot_configured_routes([route])
    row = snapshot['routes'][0]
    assert row['listed'] is True and row['metadata']['remote'] is expected_remote
    assert row['installed'] is (False if expected_remote else None)
    candidate = ModelCandidate('custom', model, True, False, False, 64000)
    accepted, _ = inventory_pool([candidate], {('custom', model): route}, snapshot, local_only=True)
    assert accepted == []


def test_connection_refused_and_alias_are_not_misreported():
    with catalog_server() as (url, state):
        state['models'] = ['small:latest']
        routes = [{'provider': 'custom', 'model': 'small', 'base_url': url, 'catalog': 'ollama'}]
        snapshot = snapshot_configured_routes(routes)
        assert snapshot['routes'][0]['listed'] is True
    unavailable = snapshot_configured_routes(routes, timeout_seconds=.2)['routes'][0]
    assert unavailable['reachable'] is False and unavailable['eligible'] is False
    assert unavailable['listed'] is None and unavailable['execution_verified'] is None


def test_real_agent_dispatch_uses_discovered_worker_and_keeps_leader_model(tmp_path, monkeypatch):
    from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall
    from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home
    from tests.waiting import wait_until
    from nara_state import SessionDB
    from run_agent import AIAgent
    import nara_yaml as yaml
    issued = set()

    def respond(request):
        body = request['body']
        model = body['model']
        if model not in issued:
            issued.add(model)
            if model == 'parent-model':
                return ToolCall('delegate_task', {'tasks': [{'goal': 'analise planilha e dashboard'}]})
            return ToolCall('terminal', {'command': 'printf inventory-worker-executed'})
        return Text('DONE')

    with FakeLLMServer(respond) as llm, catalog_server(forward=llm.base_url) as (url, state):
        state['models'] = ['child-model']
        home, manager = _runtime_home(tmp_path, monkeypatch, url, measured=True)
        config = yaml.safe_load((home / 'config.yaml').read_text())
        settings = config['delegation']['backends']['nara-measured']
        settings['inventory'] = {'version': 1, 'timeout_seconds': .5}
        settings['routes'][0]['catalog'] = 'ollama'
        settings['routes'].insert(0, {**settings['routes'][0], 'model': 'missing-model',
            'capabilities': {'supports_tools': True, 'supports_reasoning': True, 'context_window': 128000}})
        (home / 'config.yaml').write_text(yaml.safe_dump(config))
        monkeypatch.setenv('NARA_SECURITY_MODE', 'unrestricted')
        db = SessionDB(db_path=home / 'state.db')
        parent = AIAgent(provider='custom', base_url=llm.base_url, api_key='fixture-key', model='parent-model',
            max_iterations=4, session_db=db, session_id='inventory-parent', quiet_mode=True, platform='cli',
            skip_background_review=True)
        try:
            parent.run_conversation('Delegate the spreadsheet analysis.')
            rows = wait_until(lambda: [row for row in llm.main_requests() if row['model'] == 'child-model'
                and 'inventory-worker-executed' in json.dumps(row['messages'])], timeout=20, what='native worker terminal result')
            assert rows and 'missing-model' not in {row['model'] for row in llm.main_requests()}
            assert parent.model == 'parent-model' and '/api/tags' in state['requests']
        finally:
            parent.close()
            db.close()
            manager.unload()


def test_resolved_provider_auth_is_reused_for_metadata_and_never_serialized(monkeypatch):
    from providers.base import ProviderProfile
    with catalog_server() as (url, state):
        profile = ProviderProfile(name='inventory-fixture', base_url=url)
        monkeypatch.setattr('providers.get_provider_profile', lambda _: profile)
        monkeypatch.setattr('nara_cli.auth.resolve_api_key_provider_credentials',
                            lambda _: {'api_key': 'resolved-fixture-secret', 'base_url': url})
        result = snapshot_configured_routes([{'provider': 'inventory-fixture', 'model': 'small',
                                             'base_url': url, 'catalog': 'ollama'}])
        assert state['auth'] == ['Bearer resolved-fixture-secret', 'Bearer resolved-fixture-secret']
        assert result['routes'][0]['metadata']['status'] == 'observed'
        assert 'resolved-fixture-secret' not in json.dumps(result)


def test_discovery_unsupported_endpoint_keeps_runtime_route_unknown():
    snapshot = snapshot_configured_routes([{'provider': 'custom', 'model': 'valid-runtime-model',
        'base_url': 'https://example.invalid/v1?token=must-not-log', 'catalog': 'ollama'}])
    row = snapshot['routes'][0]
    assert row['eligible'] and row['reachable'] is None and row['reason'] == 'endpoint_discovery_unsupported'
    assert 'must-not-log' not in json.dumps(snapshot)


def test_unreachable_route_is_excluded_before_selection(inventory_profile):
    profile, _ = inventory_profile
    home, _, _, config = profile
    with catalog_server() as (closed_url, _):
        pass
    config['delegation']['backends']['nara-measured']['routes'][0]['base_url'] = closed_url
    (home / 'config.yaml').write_text(json.dumps(config))
    _, route, bound = prepare(profile, 'connection-refused')
    assert route['model'] == 'large'
    assert any(row['model'] == 'small' and row['inventory_reason'] == 'endpoint_unreachable'
               for row in bound['joint_decision']['excluded'])


@pytest.mark.parametrize('same_call', [False, True])
def test_slow_catalogs_do_not_lock_binding_db_and_races_freeze_one_winner(tmp_path, monkeypatch, same_call):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from plugins.mission_control.specialist_bindings import freeze_call
    from plugins.plugin_storage import plugin_db
    from contextlib import closing
    monkeypatch.setenv('NARA_HOME', str(tmp_path))
    built = []
    with catalog_server() as (url, state):
        state['catalog_barrier'] = Barrier(2)
        routes = [{'provider': 'custom', 'model': 'small', 'base_url': url, 'catalog': 'ollama'}]
        def prepare_one(index):
            snapshot = {}
            def discover():
                snapshot.update(snapshot_configured_routes(routes, timeout_seconds=10))
            def build():
                built.append(index)
                return {'args': {'goal': 'same input'}, 'snapshot': snapshot, 'winner': index}
            return freeze_call({'goal': 'same input'}, 'parent', 'shared' if same_call else str(index),
                               build, before_build=discover)
        with ThreadPoolExecutor(max_workers=2) as executor:
            futures = [executor.submit(prepare_one, index) for index in range(2)]
            results = [future.result(timeout=20) for future in futures]
        assert all(result['snapshot']['routes'][0]['listed'] is True for result in results)
        assert state['requests'].count('/api/tags') == 2
        with closing(plugin_db('mission-control', 'specialist-bindings.db')) as db:
            count = db.execute('SELECT COUNT(*) FROM bindings').fetchone()[0]
        assert count == len(built) == (1 if same_call else 2)
        if same_call:
            assert results[0] == results[1]
        before = list(state['requests'])
        with pytest.raises(ValueError, match='arguments changed'):
            freeze_call({'goal': 'changed input'}, 'parent', 'shared' if same_call else '0',
                        lambda: pytest.fail('must not rebuild'),
                        before_build=lambda: snapshot_configured_routes(routes))
        assert state['requests'] == before


def test_configuration_change_during_external_discovery_rejects_before_binding(inventory_profile, monkeypatch):
    from plugins.mission_control import model_inventory
    profile, _state = inventory_profile
    home, _, hook, config = profile
    original = model_inventory.capture_inventory
    def capture_then_change(delegation):
        snapshot = original(delegation)
        config['delegation']['backends']['nara-measured']['routes'][0]['model'] = 'changed'
        (home / 'config.yaml').write_text(json.dumps(config))
        return snapshot
    monkeypatch.setattr(model_inventory, 'capture_inventory', capture_then_change)
    env, caps = host_snapshot()
    result = hook(tool_name='delegate_task', session_id='parent', tool_call_id='config-race',
        execution_environment=env, execution_capabilities=caps,
        args={'tasks': [{'goal': 'analise planilha e dashboard'}]})
    assert result['action'] == 'error' and 'configuration changed' in result['message']


def test_registered_inventory_cli_uses_same_pipeline_without_llm(inventory_profile, capsys):
    import argparse
    from plugins.mission_control import register
    from tests.plugins.mission_control.test_plugin import _Context
    profile, state = inventory_profile
    home, _, _, config = profile
    ctx = _Context()  # Deliberately has no llm property: inspection cannot request inference.
    register(ctx)
    parser = argparse.ArgumentParser()
    ctx.command['setup_fn'](parser)
    args = parser.parse_args(['model-inventory'])
    assert ctx.command['handler_fn'](args) == 0
    observed = json.loads(capsys.readouterr().out)
    assert observed['status'] == 'observed' and observed['snapshot']['routes'][0]['installed'] is True
    assert 'fixture-secret' not in json.dumps(observed)
    config['delegation']['backends']['nara-measured'].pop('inventory')
    (home / 'config.yaml').write_text(json.dumps(config))
    before = list(state['requests'])
    assert ctx.command['handler_fn'](args) == 0
    disabled = json.loads(capsys.readouterr().out)
    assert disabled['status'] == 'disabled' and 'config.yaml' in disabled['message']
    assert state['requests'] == before


def test_inactive_inventory_does_not_query_or_rewrite_backend(inventory_profile):
    profile, state = inventory_profile
    home, _, hook, config = profile
    config['delegation']['backend'] = 'default'
    (home / 'config.yaml').write_text(json.dumps(config))
    env, caps = host_snapshot()
    result = hook(tool_name='delegate_task', session_id='parent', tool_call_id='inactive',
        execution_environment=env, execution_capabilities=caps,
        args={'tasks': [{'goal': 'analise planilha e dashboard'}]})
    assert result['action'] == 'modify' and state['requests'] == []
    task = {**result['args']['tasks'][0], 'index': 0}
    assert 'delegation_binding' not in task
    assert 'model_inventory' not in task and 'ordinary_route' not in task


def test_inventory_route_extensions_survive_generic_editor_cleaning():
    from nara_cli.web_routers.delegation import _clean_model_option
    route = {'name': 'local', 'description': 'Local measured worker', 'model': 'small', 'provider': 'custom', 'catalog': 'ollama',
             'capabilities': {'supports_tools': True, 'context_window': 32000}}
    cleaned = _clean_model_option(0, route, {}, MeasuredDelegationProvider().route_keys)
    assert cleaned['catalog'] == 'ollama' and cleaned['capabilities'] == route['capabilities']
