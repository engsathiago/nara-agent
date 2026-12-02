"""The real preparation hook freezes local scoped routes before native dispatch."""

import json
import sqlite3

import pytest

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import verified_bound_specialist
from tests.plugins.mission_control.test_specialist_dispatch import dispatch_profile as profile_fixture, invoke


@pytest.fixture
def scoped_profile(tmp_path, monkeypatch):
    home, catalog, hook = profile_fixture.__wrapped__(tmp_path, monkeypatch)
    path = home / 'config.yaml'
    config = json.loads(path.read_text())
    config['delegation'] = {'backend': 'nara-measured', 'max_iterations': 6,
        'backends': {'nara-measured': {
            'scoped_terminal': {'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/nara-eval.sock'},
            'routes': [{'provider': 'custom', 'model': model, 'base_url': 'http://127.0.0.1:11434/v1',
                        'api_key': 'no-key-required', 'capabilities': {'supports_tools': True,
                        'supports_reasoning': reasoning, 'context_window': context}}
                       for model, reasoning, context in [('small-local', True, 32000), ('large-local', False, 64000)]]}}}
    config['delegation']['backends']['nara-measured']['routes'].append({
        'provider': 'custom', 'model': 'cloud-route', 'base_url': 'https://provider.invalid/v1',
        'api_key': 'UNFORWARDED-CLOUD-SECRET', 'capabilities': {'supports_tools': True,
        'supports_reasoning': True, 'context_window': 128000}})
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
        'legiao:analista_dados': {'version': 1, 'toolsets': ['file', 'terminal'], 'max_iterations': 3}}
    path.write_text(json.dumps(config))
    return home, catalog, hook, config


def task(goal='analise planilha e dashboard', **overrides):
    return {'goal': goal, 'context': 'ASSIGNED-INPUT', 'execution': 'scoped_terminal',
            'memory_ids': ['memory-one'], **overrides}


def prepare(profile, requested, call='scoped-one'):
    _, _, hook, _ = profile
    directive = invoke(hook, {'tasks': [requested]}, call)
    assert directive['action'] == 'modify', directive
    return {**directive['args']['tasks'][0], 'index': 0}


def test_scoped_route_excludes_model_below_runtime_context_floor(scoped_profile):
    prepared = prepare(scoped_profile, task(), 'context-floor')
    route = MeasuredDelegationProvider().route_task(prepared, scoped_profile[3]['delegation'])
    assert route['model'] == 'large-local'


def test_scoped_route_refuses_only_subfloor_model_before_child(scoped_profile):
    home, _, _, config = scoped_profile
    routes = config['delegation']['backends']['nara-measured']['routes']
    config['delegation']['backends']['nara-measured']['routes'] = routes[:1]
    (home / 'config.yaml').write_text(json.dumps(config))
    directive = invoke(scoped_profile[2], {'tasks': [task()]}, 'context-floor-only-small')
    assert directive['action'] == 'error'
    assert 'No configured local scoped route' in directive['message']


def test_scoped_binding_replays_prompt_route_and_memory_without_reselecting(scoped_profile, monkeypatch):
    home, catalog, _, config = scoped_profile
    requested = task()
    prepared = prepare(scoped_profile, requested)
    backend = MeasuredDelegationProvider()
    first = backend.route_task(prepared, config['delegation'])
    assert first['model'] == 'large-local'
    assert first['worker_profile'] == {'version': 1, 'toolsets': ['terminal'], 'max_iterations': 3}
    assert first['scoped_execution']['memory_ids'] == ['memory-one']
    assert 'SECRET-DATA-PROMPT' in prepared['context'] and requested['context'] == 'ASSIGNED-INPUT'
    assert 'api_key' not in first
    commands = json.loads(catalog.commands_path.read_text())
    commands['commands'][0]['instructions'] = 'UPDATED-SPECIALIST-PROMPT'
    catalog.commands_path.write_text(json.dumps(commands))
    with monkeypatch.context() as patch:
        def no_reselection(*_args, **_kwargs):
            raise AssertionError('A replay must not consult changed model rankings')
        patch.setattr('plugins.mission_control.specialists.ModelCapabilityRegistry.select', no_reselection)
        assert prepare(scoped_profile, requested) == prepared
        assert backend.route_task(prepared, config['delegation']) == first
    later = prepare(scoped_profile, task(min_context=64000), 'scoped-later')
    assert 'UPDATED-SPECIALIST-PROMPT' in later['context']
    assert backend.route_task(later, config['delegation'])['model'] == 'large-local'
    with sqlite3.connect(home / 'plugin-data/mission-control/specialist-bindings.db') as db:
        payloads = '\n'.join(row[0] for row in db.execute('SELECT payload FROM bindings'))
        assert 'no-key-required' not in payloads and 'UNFORWARDED-CLOUD-SECRET' not in payloads


def test_unmatched_and_disabled_specialists_still_bind_an_honest_scoped_task(scoped_profile):
    home, _, _, config = scoped_profile
    prepared = prepare(scoped_profile, task('Reply HELLO'))
    bound = verified_bound_specialist(prepared['delegation_binding'], prepared)
    assert bound['selected'] is None and bound['instructions'] == ''
    assert prepared['context'] == 'ASSIGNED-INPUT'
    route = MeasuredDelegationProvider().route_task(prepared, config['delegation'])
    assert route['worker_profile']['toolsets'] == ['terminal']
    assert route['worker_profile']['max_iterations'] == 6
    config['plugins']['entries']['mission_control']['settings']['specialist_delegation'] = False
    (home / 'config.yaml').write_text(json.dumps(config))
    disabled = prepare(scoped_profile, task(), 'disabled')
    assert disabled['context'] == 'ASSIGNED-INPUT'
    assert MeasuredDelegationProvider().route_task(disabled, config['delegation'])['scoped_execution']


@pytest.mark.parametrize('changed', [
    {'memory_ids': ['memory-other']}, {'context': 'REPLACED'}, {'execution': 'default'},
    {'goal': 'Different goal'}, {'index': 1}, {'min_context': 64000},
    {'delegation_binding': '0' * 48},
])
def test_bound_scope_cannot_be_changed_before_routing(scoped_profile, changed):
    prepared = prepare(scoped_profile, task())
    altered = {**prepared, **changed}
    with pytest.raises(DelegationRouteError, match='binding|memory_ids'):
        MeasuredDelegationProvider().route_task(altered, scoped_profile[3]['delegation'])


def test_configuration_change_refuses_frozen_route_without_silent_fallback(scoped_profile):
    home, _, _, config = scoped_profile
    requested = task()
    prepared = prepare(scoped_profile, requested)
    config['delegation']['backends']['nara-measured']['routes'][0]['model'] = 'replacement-model'
    (home / 'config.yaml').write_text(json.dumps(config))
    assert prepare(scoped_profile, requested) == prepared
    with pytest.raises(DelegationRouteError, match='configuration changed'):
        MeasuredDelegationProvider().route_task(prepared, config['delegation'])


def test_scoped_mode_requires_opt_in_and_hook_issued_binding(scoped_profile):
    home, _, hook, config = scoped_profile
    backend = MeasuredDelegationProvider()
    assert set(backend.task_parameters(config['delegation'])) >= {'execution', 'memory_ids'}
    with pytest.raises(DelegationRouteError, match='binding'):
        backend.route_task({**task(), 'index': 0}, config['delegation'])
    del config['delegation']['backends']['nara-measured']['scoped_terminal']
    (home / 'config.yaml').write_text(json.dumps(config))
    assert 'execution' not in backend.task_parameters(config['delegation'])
    denied = invoke(hook, {'tasks': [task()]}, 'not-enabled')
    assert denied['action'] == 'error' and 'Configure scoped_terminal' in denied['message']


@pytest.mark.parametrize('ids', [[], ['same', 'same'], 'memory-one', [1], [None], ['a' * 129]])
def test_invalid_memory_ids_fail_in_preparation(scoped_profile, ids):
    denied = invoke(scoped_profile[2], {'tasks': [task(memory_ids=ids)]}, 'bad-ids')
    assert denied['action'] == 'error' and 'memory_ids' in denied['message']


def test_cloud_and_secret_routes_are_not_frozen_as_local_workers(scoped_profile):
    home, _, hook, config = scoped_profile
    for route in config['delegation']['backends']['nara-measured']['routes']:
        route['api_key'] = 'UNFORWARDED-SECRET'
    (home / 'config.yaml').write_text(json.dumps(config))
    denied = invoke(hook, {'tasks': [task()]}, 'secret-route')
    assert denied['action'] == 'error' and 'No configured local scoped route' in denied['message']


def test_incompatible_model_profile_is_skipped_but_specialist_ceiling_is_authoritative(scoped_profile):
    home, _, hook, config = scoped_profile
    pool = config['delegation']['backends']['nara-measured']['routes']
    pool[0]['worker_profile'] = {'version': 1, 'toolsets': ['file'], 'max_iterations': 1}
    pool[1]['worker_profile'] = {'version': 1, 'toolsets': ['terminal', 'file'], 'max_iterations': 2}
    (home / 'config.yaml').write_text(json.dumps(config))
    prepared = prepare(scoped_profile, task())
    route = MeasuredDelegationProvider().route_task(prepared, config['delegation'])
    assert route['model'] == 'large-local'
    assert route['worker_profile'] == {'version': 1, 'toolsets': ['terminal'], 'max_iterations': 2}
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'][
        'legiao:analista_dados']['toolsets'] = ['file']
    (home / 'config.yaml').write_text(json.dumps(config))
    denied = invoke(hook, {'tasks': [task()]}, 'specialist-denied')
    assert denied['action'] == 'error' and 'specialist profile must permit terminal' in denied['message']


def test_scoped_task_does_not_claim_vision_support(scoped_profile):
    denied = invoke(scoped_profile[2], {'tasks': [task(requires_vision=True)]}, 'vision-denied')
    assert denied['action'] == 'error' and 'does not support image' in denied['message']
