"""The registered delegation hook freezes workspace authority and independently grades its files."""

import copy
import hashlib
import json

import pytest

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.joint_capabilities import effective_tools
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.outcome_contracts import configuration_key
from plugins.mission_control.specialist_bindings import canonical, digest, verified_bound_specialist
from plugins.mission_control.worker_performance import WorkerPerformance
from tests.plugins.mission_control.test_joint_selection import (
    GOAL_A, GOAL_B, GOAL_C, host_snapshot, joint_profile as base_fixture, prepare,
)
from tests.plugins.mission_control.test_worker_deliveries import CONTRACT, bundle
from tests.plugins.mission_control.test_worker_outcomes import emit, observation


@pytest.fixture
def workspace_profile(tmp_path, monkeypatch):
    home, catalog, hook, config = base_fixture.__wrapped__(tmp_path, monkeypatch)
    settings = config['delegation']['backends']['nara-measured']
    settings['scoped_workspace'] = {'terminal': {'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/docker.sock'},
        'budgets': {'max_output_tokens': 1024, 'run_seconds': 60}, 'output_contracts': {'metrics': CONTRACT}}
    grader = tmp_path / 'file_grader.py'
    grader.write_text('''import base64,json,pathlib,sys
case=json.load(sys.stdin)['case']
items={item['path']:base64.b64decode(item['content_base64']) for item in case['artifacts']}
score=float(items=={'source.py':b'print(42)\\n'})
pathlib.Path('proof.json').write_text(json.dumps({'score':score,'paths':list(items)}))
print(json.dumps({'score':score,'artifact_paths':['proof.json']}))
''')
    settings['outcome_evaluators']['metrics'].update(evaluator_path=str(grader), sha256=hashlib.sha256(grader.read_bytes()).hexdigest())
    (home / 'config.yaml').write_text(json.dumps(config))
    return home, catalog, hook, config


def snapshot():
    return host_snapshot({'file': ['read_file', 'search_files', 'write_file', 'patch'], 'terminal': ['terminal', 'process_manage']})


@pytest.mark.parametrize(('goal', 'required', 'tools'), [
    (GOAL_C, ('read_file',), ['file']), (GOAL_A, ('terminal',), ['terminal']),
    (GOAL_B, ('terminal', 'write_file'), ['file', 'terminal']),
])
def test_native_hook_freezes_distinct_supported_workspace_profiles(workspace_profile, goal, required, tools):
    task, route, _, caps = prepare(workspace_profile, 'profile', goal, required=required,
        execution='scoped_workspace', snapshot=snapshot())
    assert route['worker_profile']['toolsets'] == tools
    assert route['scoped_execution']['version'] == 2
    assert route['scoped_execution']['workspace']['inputs'] == []
    assert 'process_manage' not in effective_tools(route, caps)
    bound = verified_bound_specialist(task['delegation_binding'], task)
    assert bound['workspace_spec'] == route['scoped_execution']
    assert route['observation_context']['binding_token'] == task['delegation_binding']


def test_native_hook_selects_cloud_workspace_without_freezing_a_credential(workspace_profile):
    home, _, _, config = workspace_profile
    settings = config['delegation']['backends']['nara-measured']
    settings['routes'] = [{
        'provider': 'ollama-cloud', 'model': 'fixture:cloud',
        'base_url': 'https://ollama.com/v1',
        'worker_profile': {'version': 1, 'toolsets': ['file'], 'max_iterations': 4},
        'capabilities': {'supports_tools': True, 'supports_vision': False,
                         'supports_reasoning': False, 'context_window': 131072},
    }]
    (home / 'config.yaml').write_text(json.dumps(config))
    task, route, _, _ = prepare(workspace_profile, 'cloud-files', GOAL_C,
                                required=('read_file',), execution='scoped_workspace', snapshot=snapshot())
    assert route['provider'] == 'ollama-cloud'
    assert route['scoped_execution']['backend'] == 'ollama-cloud-workspace'
    assert verified_bound_specialist(task['delegation_binding'], task)['workspace_spec'] == route['scoped_execution']
    assert 'api_key' not in route and 'api_key' not in json.dumps(task)


@pytest.mark.parametrize(('content', 'duration'), [(b'print(42)\n', 100), (b'x' * (1024 * 1024), 100), (b'print(42)\n', None)])
def test_native_stop_grades_only_authenticated_file_delivery_and_replay_does_not_regrade(workspace_profile, content, duration):
    from plugins.mission_control.ledger import ExperienceLedger
    home, _, _, config = workspace_profile
    contract = config['delegation']['backends']['nara-measured']['scoped_workspace']['output_contracts']['metrics']
    contract = {**contract, 'max_total_bytes': 1024 * 1024, 'max_file_bytes': 1024 * 1024}
    config['delegation']['backends']['nara-measured']['scoped_workspace']['output_contracts']['metrics'] = contract
    (home / 'config.yaml').write_text(json.dumps(config))
    task, route, env, caps = prepare(workspace_profile, 'files', GOAL_C, required=('read_file',),
        execution='scoped_workspace', snapshot=snapshot())
    event = observation(task, route, 'files', answer='Not an oracle answer', environment=env)
    event['outcome']['duration_ms'] = duration
    event['execution_capabilities'] = caps
    tools = sorted(effective_tools(route, caps))
    event['runtime']['tools'] = tools
    event['runtime']['callable_surface'] = {'status': 'known', 'tools': tools, 'tools_schema_sha256': 'b' * 64}
    spec = route['scoped_execution']
    event['runtime']['workspace_execution'] = {'version': 1,
        'input_manifest_sha256': spec['workspace']['input_manifest_sha256'],
        'output_contract_sha256': digest(canonical(contract)), 'budgets': spec['budgets']}
    event['route']['attempts'][0]['tools'] = tools
    emit(event, 'start')
    provider = MeasuredDelegationProvider()
    request = {'version': 1, 'identity': {key: value for key, value in event['identity'].items() if key != 'child_session_id'},
        'execution': route['scoped_execution'], 'observation_context': route['observation_context'], 'plan_sha256': digest('files')}
    assert provider.prepare_workspace(request, {})['files'] == []
    # A global artifact with a forged producer is deliberately not part of this sealed delivery.
    ArtifactStore.open_default().put_bytes('ordinary', b'poison', producer_id='worker-files', metadata={'task_id': 'worker-files'})
    sealed = bundle(request, content=content)
    sealed['manifest']['output_contract_sha256'] = digest(canonical(contract))
    event['workspace_delivery'] = provider.commit_workspace_delivery(sealed, {})
    ack = emit(event, 'stop')
    assert ack == {'workspace_observation_ack': {'version': 1, 'execution_sha256': digest(canonical(event))}}
    rows = WorkerPerformance.open_default().summaries('metrics')
    assert len(rows) == 1 and rows[0]['mean_score'] == float(content == b'print(42)\n')
    assert rows[0]['mean_duration_ms'] == duration
    assert rows[0]['timed_sample_count'] == int(duration is not None)
    assert rows[0]['unknown_duration_count'] == int(duration is None)
    events = ExperienceLedger.open_default().events('ordinary')
    assert emit(event, 'stop') == ack
    assert ExperienceLedger.open_default().events('ordinary') == events


def test_workspace_input_and_contract_are_frozen_but_case_hash_is_not_a_new_routing_cohort(workspace_profile):
    task, route, _, _ = prepare(workspace_profile, 'frozen', GOAL_C, required=('read_file',),
        execution='scoped_workspace', snapshot=snapshot())
    changed_task = {**task, 'input_artifacts': [{'delivery_id': '1' * 64, 'source_path': 'source.py', 'path': 'x.py'}]}
    with pytest.raises(ValueError, match='binding fields changed'):
        verified_bound_specialist(task['delegation_binding'], changed_task)
    bound = verified_bound_specialist(task['delegation_binding'], task)
    changed = copy.deepcopy(route)
    changed['scoped_execution']['workspace'].update(inputs=[{'delivery_id': '1' * 64}], input_manifest_sha256='2' * 64)
    assert configuration_key(bound, changed) == configuration_key(bound, route)
    changed['scoped_execution']['workspace']['output_contract']['max_files'] = 3
    assert configuration_key(bound, changed) != configuration_key(bound, route)


def test_unavailable_process_manage_is_rejected_before_a_worker_is_created(workspace_profile):
    _, _, hook, _ = workspace_profile
    env, caps = snapshot()
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id='unavailable',
        execution_environment=env, execution_capabilities=caps, args={'tasks': [{
            'goal': GOAL_A, 'task_category': 'metrics', 'execution': 'scoped_workspace', 'required_tools': ['process_manage']}]})
    assert directive['action'] == 'error'
    assert 'required capabilities' in directive['message']


def test_workspace_reports_runtime_context_floor_before_child(workspace_profile):
    home, _, hook, config = workspace_profile
    settings = config['delegation']['backends']['nara-measured']
    settings['routes'] = settings['routes'][:1]
    (home / 'config.yaml').write_text(json.dumps(config))
    env, caps = snapshot()
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id='workspace-context-floor',
        execution_environment=env, execution_capabilities=caps, args={'tasks': [{
            'goal': GOAL_A, 'task_category': 'metrics', 'execution': 'scoped_workspace',
            'required_tools': ['terminal']}]})
    assert directive['action'] == 'error'
    assert '64,000-token minimum' in directive['message']


def test_workspace_fallback_excludes_an_observed_remote_model(workspace_profile):
    from plugins.mission_control.workspace_routing import freeze_workspace_spec, prepare_workspace_route
    _, _, _, configured = workspace_profile
    config = configured['delegation']
    task = {'goal': GOAL_A, 'execution': 'scoped_workspace', 'task_category': 'metrics'}
    bound = {'workspace_spec': freeze_workspace_spec(task, config, 'parent'), 'model_inventory': {
        'routes': [{'provider': 'custom', 'model': model, 'eligible': True, 'metadata': {'remote': remote}}
                   for model, remote in [('small', True), ('large', False)]]}}
    result = prepare_workspace_route(task, config, bound)
    assert result['scoped_route']['model'] == 'large'


@pytest.mark.parametrize('invalid', ['a' * 200, 'á' * 100, '/'.join(['x'] * 9)])
def test_unsupported_container_path_is_rejected_before_binding_or_worker(workspace_profile, invalid):
    from plugins.mission_control.store import MissionStore
    home, _, hook, config = workspace_profile
    settings = config['delegation']['backends']['nara-measured']['scoped_workspace']
    settings['output_contracts']['metrics'] = {**CONTRACT, 'required_paths': [invalid]}
    (home / 'config.yaml').write_text(json.dumps(config))
    env, caps = snapshot()
    result = hook(tool_name='delegate_task', session_id='parent', tool_call_id='invalid-path',
        execution_environment=env, execution_capabilities=caps, args={'tasks': [{
            'goal': GOAL_C, 'task_category': 'metrics', 'execution': 'scoped_workspace', 'required_tools': ['read_file']}]})
    assert result['action'] == 'error' and 'relative file path' in result['message']
    assert not MissionStore.open_default().get('ordinary').task_states
    import sqlite3
    with sqlite3.connect(home / 'plugin-data' / 'mission-control' / 'specialist-bindings.db') as db:
        assert db.execute('SELECT count(*) FROM bindings').fetchone()[0] == 0
