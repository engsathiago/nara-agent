"""The registered runtime hook binds complete specialist instructions to child tasks."""

import copy
import json

import pytest

from plugins import mission_control
from tests.plugins.mission_control.test_plugin import _Context
from tests.plugins.mission_control.test_specialists import _legiao


@pytest.fixture
def dispatch_profile(tmp_path, monkeypatch):
    home = tmp_path / 'profile'
    home.mkdir()
    monkeypatch.setenv('NARA_HOME', str(home))
    monkeypatch.delenv('NARA_LEGIAO_HOME', raising=False)
    catalog = _legiao(tmp_path)
    config = {'plugins': {'entries': {'mission_control': {'settings': {'legiao_path': str(catalog.root)}}}}}
    (home / 'config.yaml').write_text(json.dumps(config), encoding='utf-8')
    ctx = _Context()
    mission_control.register(ctx)
    return home, catalog, ctx.hooks['pre_tool_call']


def invoke(hook, args, call='call-1'):
    return hook(tool_name='delegate_task', args=args, session_id='parent', tool_call_id=call)


def test_full_selected_instructions_are_frozen_per_call_without_mutating_parent(dispatch_profile):
    _, catalog, hook = dispatch_profile
    args = {'tasks': [{'goal': 'analise a planilha e dashboard', 'context': 'Keep original context'},
                      {'goal': 'calcular preço e margem'}, {'goal': 'Reply HELLO'}]}
    original = copy.deepcopy(args)
    first = invoke(hook, args)
    assert first and first['action'] == 'modify', first
    tasks = first['args']['tasks']
    assert 'SECRET-DATA-PROMPT' in tasks[0]['context'] and 'SECRET-PRICE-PROMPT' not in tasks[0]['context']
    assert 'Keep original context' in tasks[0]['context']
    assert 'SECRET-PRICE-PROMPT' in tasks[1]['context'] and 'SECRET-DATA-PROMPT' not in tasks[1]['context']
    assert tasks[2] == original['tasks'][2]
    assert args == original
    commands = json.loads(catalog.commands_path.read_text(encoding='utf-8-sig'))
    commands['commands'][0]['instructions'] = 'UPDATED-DATA-PROMPT'
    catalog.commands_path.write_text(json.dumps(commands), encoding='utf-8')
    assert invoke(hook, args) == first
    second = invoke(hook, args, 'call-2')
    assert 'UPDATED-DATA-PROMPT' in second['args']['tasks'][0]['context']
    assert 'SECRET-DATA-PROMPT' in first['args']['tasks'][0]['context']
    conflict = invoke(hook, {'tasks': [{'goal': 'different task'}]})
    assert conflict['action'] == 'error' and 'changed' in conflict['message']


def test_single_goal_and_controls_keep_native_semantics(dispatch_profile):
    _, _, hook = dispatch_profile
    args = {'goal': 'analise planilha de vendas', 'context': 'Inputs belong here', 'max_iterations': 7}
    prepared = invoke(hook, args)
    assert prepared and prepared['action'] == 'modify', prepared
    assert 'SECRET-DATA-PROMPT' in prepared['args']['context']
    assert prepared['args']['max_iterations'] == 7
    assert hook(tool_name='delegate_task', args={'action': 'stop', 'subagent_id': 'child'}) is None
    assert hook(tool_name='read_file', args={'path': 'any'}) is None


def test_changed_selected_prompt_stops_before_child_dispatch(dispatch_profile, monkeypatch):
    from plugins.mission_control.specialists import SpecialistResolver

    _, _, hook = dispatch_profile
    original = SpecialistResolver.load_selected
    def changed(self, source, specialist_id):
        loaded = original(self, source, specialist_id)
        return {**loaded, 'instructions': 'changed after metadata selection'}
    monkeypatch.setattr(SpecialistResolver, 'load_selected', changed)
    result = invoke(hook, {'goal': 'analise a planilha'})
    assert result and result['action'] == 'error' and 'hash' in result['message'], result


def test_corrupt_binding_is_not_reused_and_disabled_mode_preserves_call(dispatch_profile):
    import sqlite3

    home, _, hook = dispatch_profile
    args = {'goal': 'analise planilha'}
    assert invoke(hook, args)['action'] == 'modify'
    path = home / 'plugin-data' / 'mission-control' / 'specialist-bindings.db'
    with sqlite3.connect(path) as db:
        db.execute("UPDATE bindings SET payload='{}'")
    result = invoke(hook, args)
    assert result['action'] == 'error' and 'hash' in result['message']
    config_path = home / 'config.yaml'
    config = json.loads(config_path.read_text(encoding='utf-8-sig'))
    config['plugins']['entries']['mission_control']['settings']['specialist_delegation'] = False
    config_path.write_text(json.dumps(config), encoding='utf-8')
    assert invoke(hook, args) is None


def test_same_call_identity_is_isolated_by_profile(dispatch_profile, tmp_path, monkeypatch):
    _, _, hook = dispatch_profile
    args = {'goal': 'analise planilha'}
    assert 'SECRET-DATA-PROMPT' in invoke(hook, args)['args']['context']
    other = tmp_path / 'other-profile'
    other.mkdir()
    (other / 'config.yaml').write_text('{}', encoding='utf-8')
    monkeypatch.setenv('NARA_HOME', str(other))
    assert invoke(hook, args) is None


def test_native_skill_preserves_reference_location(dispatch_profile):
    home, _, hook = dispatch_profile
    skill = home / 'skills' / 'spectroscopy'
    skill.mkdir(parents=True)
    path = skill / 'SKILL.md'
    text = '---\nname: spectroscopy\ndescription: spectroscopy wavelength\n---\nRead references/calibration.md.\n'
    path.write_text(text, encoding='utf-8')
    result = invoke(hook, {'goal': 'spectroscopy wavelength'}, 'skill-call')
    assert result['action'] == 'modify'
    assert text in result['args']['context'] and str(path) in result['args']['context']


def test_unrelated_task_does_not_receive_a_prompt_for_one_shared_word(dispatch_profile):
    _, _, hook = dispatch_profile
    assert invoke(hook, {'goal': 'Criar backend API Python com banco de dados'}) is None


def test_ambiguous_metadata_does_not_pick_a_specialist_by_identifier(dispatch_profile):
    _, catalog, hook = dispatch_profile
    agents = json.loads(catalog.agents_path.read_text(encoding='utf-8-sig'))
    commands = json.loads(catalog.commands_path.read_text(encoding='utf-8-sig'))
    agents['agents'].append({**agents['agents'][0], 'id': 'other-data-specialist'})
    commands['commands'].append({**commands['commands'][0], 'name': 'other-data-specialist',
                                 'instructions': 'OTHER-DATA-INSTRUCTIONS'})
    catalog.agents_path.write_text(json.dumps(agents), encoding='utf-8')
    catalog.commands_path.write_text(json.dumps(commands), encoding='utf-8')
    assert invoke(hook, {'goal': 'analise planilha e dashboard'}) is None


def test_operator_profile_binding_preserves_specialist_hash_and_fails_on_tamper(dispatch_profile):
    import sqlite3
    from agent.delegation_provider import DelegationRouteError
    from plugins.mission_control.specialist_bindings import canonical, digest, verified_bound_specialist

    home, _, hook = dispatch_profile
    config_path = home / 'config.yaml'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    config['delegation'] = {'backend': 'nara-measured', 'backends': {'nara-measured': {'routes': [
        {'provider': 'custom', 'model': 'fixture-model', 'base_url': 'http://127.0.0.1:9/v1',
         'api_key': 'fixture-key', 'capabilities': {'supports_tools': True,
            'supports_vision': False, 'supports_reasoning': False, 'context_window': 32000}}]}}}
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
        'legiao:analista_dados': {'version': 1, 'toolsets': ['file'], 'max_iterations': 2}}
    config_path.write_text(json.dumps(config), encoding='utf-8')
    prepared = invoke(hook, {'tasks': [{'goal': 'analise planilha e dashboard'}]}, 'bound-hash')
    assert prepared['action'] == 'modify'
    task = {**prepared['args']['tasks'][0], 'index': 0}
    bound = verified_bound_specialist(task['delegation_binding'], task)
    assert bound['selected']['prompt_hash'] == digest(bound['instructions'])
    single = invoke(hook, {'goal': 'analise planilha e dashboard'}, 'single-bound')
    assert single['args']['tasks'][0]['delegation_binding']
    path = home / 'plugin-data' / 'mission-control' / 'specialist-bindings.db'
    with sqlite3.connect(path) as db:
        binding_id, payload = db.execute('SELECT b.id, b.payload FROM bindings b '
            'JOIN task_bindings t ON t.binding_id=b.id WHERE t.token=?',
            (task['delegation_binding'],)).fetchone()
        changed = json.loads(payload)
        changed['specialists'][0]['selected']['prompt_hash'] = '0' * 64
        encoded = canonical(changed)
        db.execute('UPDATE bindings SET payload=?, payload_hash=? WHERE id=?',
                   (encoded, digest(encoded), binding_id))
    with pytest.raises(DelegationRouteError, match='failed verification'):
        verified_bound_specialist(task['delegation_binding'], task)


def test_operator_profile_requires_measured_backend(dispatch_profile):
    home, _, hook = dispatch_profile
    config_path = home / 'config.yaml'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
        'legiao:analista_dados': {'version': 1, 'toolsets': ['file'], 'max_iterations': 2}}
    config_path.write_text(json.dumps(config), encoding='utf-8')
    directive = invoke(hook, {'goal': 'analise planilha e dashboard'}, 'wrong-backend')
    assert directive['action'] == 'error' and 'nara-measured' in directive['message']


def _route_profile(toolsets, max_iterations=2):
    return {'version': 1, 'toolsets': toolsets, 'max_iterations': max_iterations}


def _mixed_route_config():
    routes = [
        {'provider': 'custom', 'model': 'terminal-only',
         'capabilities': {'supports_tools': True, 'context_window': 64000},
         'worker_profile': _route_profile(['terminal'])},
        {'provider': 'custom', 'model': 'file-worker',
         'capabilities': {'supports_tools': True, 'context_window': 32000},
         'worker_profile': _route_profile(['file', 'web'])},
    ]
    return {'backend': 'nara-measured', 'backends': {'nara-measured': {'routes': routes}}}


def test_prepared_worker_freezes_compatible_route_and_limits(dispatch_profile):
    from plugins.mission_control.worker_routing import frozen_ordinary_route, prepare_ordinary_route

    home, _, _ = dispatch_profile
    config = _mixed_route_config()
    (home / 'config.yaml').write_text(json.dumps({'delegation': config}), encoding='utf-8')
    task = {'task_category': 'spreadsheet'}
    bound = {'operator_profile': _route_profile(['file', 'browser'], max_iterations=4)}
    bound.update(prepare_ordinary_route(task, config, bound))
    restored = frozen_ordinary_route(bound, config)
    assert restored['model'] == 'file-worker'
    assert restored['worker_profile'] == _route_profile(['file'])


@pytest.mark.parametrize(('profile', 'error'), [
    (_route_profile(['terminal']), 'no common toolset'),
    (_route_profile([], max_iterations=0), 'worker_profile.toolsets'),
])
def test_prepared_worker_refuses_disjoint_pool_or_malformed_policy(profile, error):
    from agent.delegation_provider import DelegationRouteError
    from plugins.mission_control.worker_routing import prepare_ordinary_route

    config = _mixed_route_config()
    config['backends']['nara-measured']['routes'][1]['worker_profile'] = profile
    with pytest.raises(DelegationRouteError, match=error):
        prepare_ordinary_route({'task_category': 'spreadsheet'}, config,
                               {'operator_profile': _route_profile(['file'])})


def test_native_profile_only_binding_routes_to_compatible_worker(dispatch_profile):
    from plugins.mission_control.measured_delegation import MeasuredDelegationProvider

    home, _, hook = dispatch_profile
    config_path = home / 'config.yaml'
    config = json.loads(config_path.read_text(encoding='utf-8'))
    config['delegation'] = _mixed_route_config()
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
        'legiao:analista_dados': _route_profile(['file'], max_iterations=4),
    }
    config_path.write_text(json.dumps(config), encoding='utf-8')
    prepared = invoke(hook, {'tasks': [{'goal': 'analise planilha e dashboard'}]})
    assert prepared['action'] == 'modify'
    task = {**prepared['args']['tasks'][0], 'index': 0}
    chosen = MeasuredDelegationProvider().route_task(task, config['delegation'])
    assert chosen['model'] == 'file-worker'
    assert chosen['worker_profile'] == _route_profile(['file'])
