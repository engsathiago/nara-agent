"""Automatic exploration keeps the incumbent and only learns from comparable paired deliveries."""

import json

import pytest

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import verified_bound_specialist
from plugins.mission_control.store import MissionStore
from plugins.mission_control.worker_performance import WorkerPerformance
from tests.plugins.mission_control.test_joint_selection import joint_profile as base_fixture, host_snapshot, GOAL_A
from tests.plugins.mission_control.test_worker_outcomes import observation


@pytest.fixture
def exploration_profile(tmp_path, monkeypatch):
    home, catalog, hook, config = base_fixture.__wrapped__(tmp_path, monkeypatch)
    content = json.loads(catalog.agents_path.read_text())
    content['agents'] = content['agents'][:1]
    catalog.agents_path.write_text(json.dumps(content))
    settings = config['delegation']['backends']['nara-measured']
    settings['scoped_terminal'] = {'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/test.sock'}
    settings['routes'][0]['capabilities']['context_window'] = 64000
    settings['routes'][1]['capabilities']['context_window'] = 128000
    settings['exploration'] = {'metrics': {'version': 1, 'max_fraction': .25, 'max_challengers': 1}}
    (home / 'config.yaml').write_text(json.dumps(config))
    return home, catalog, hook, config


def prepare(profile, call):
    _, _, hook, config = profile
    env, caps = host_snapshot()
    args = {'tasks': [{'goal': GOAL_A, 'context': 'same public problem', 'task_category': 'metrics',
                      'execution': 'scoped_terminal', 'memory_ids': ['numbers'], 'required_tools': ['terminal']}]}
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id=call,
                     execution_environment=env, execution_capabilities=caps, args=args)
    assert directive['action'] == 'modify', directive
    tasks = [{**task, 'index': index} for index, task in enumerate(directive['args']['tasks'])]
    routes = [MeasuredDelegationProvider().route_task(task, config['delegation']) for task in tasks]
    return tasks, routes, env, caps


def event_for(prepared, call, index, answer='0'):
    tasks, routes, env, caps = prepared
    event = observation(tasks[index], routes[index], call, answer, environment=env)
    event['identity'].update(task_index=index, worker_id=f'{call}-{index}', child_session_id=None)
    event['execution_capabilities'] = caps
    event['runtime']['callable_surface'] = {'status': 'known', 'tools': ['terminal'], 'tools_schema_sha256': 'b' * 64}
    if routes[index].get('execution_pair'):
        event['execution_pair'] = {**routes[index]['execution_pair'], 'snapshot_sha256': 'c' * 64,
                                   'execution_budget_sha256': 'd' * 64}
    return event


def emit(execution, phase):
    from plugins.mission_control.delegate_workers import observe_delegate_worker
    identity = execution['identity']
    observe_delegate_worker(phase=phase, parent_session_id=identity['parent_session_id'],
        child_session_id=None, worker_id=identity['worker_id'], worker_kind='scoped_memory',
        status='completed' if phase == 'stop' else None,
        model=execution['route']['planned']['model'], provider=execution['route']['planned']['provider'],
        execution={**execution, 'outcome': None} if phase == 'start' else execution)


def bootstrap(profile):
    for index in range(3):
        prepared = prepare(profile, f'normal-{index}')
        assert len(prepared[0]) == 1
        event = event_for(prepared, f'normal-{index}', 0)
        emit(event, 'start')
        emit(event, 'stop')


def test_automatic_challenger_preserves_incumbent_quota_and_replay(exploration_profile):
    bootstrap(exploration_profile)
    prepared = prepare(exploration_profile, 'compare')
    tasks, routes, _, _ = prepared
    assert [route['model'] for route in routes] == ['small', 'large']
    assert [route['execution_pair']['role'] for route in routes] == ['control', 'challenger']
    assert tasks[0]['goal'] == tasks[1]['goal'] and tasks[0]['memory_ids'] == tasks[1]['memory_ids']
    assert routes[0]['worker_profile'] == routes[1]['worker_profile']
    replay = prepare(exploration_profile, 'compare')
    assert replay[:2] == prepared[:2]
    mission = MissionStore.open_default().get('ordinary')
    assert len(mission.worker_exploration['baselines']) == 3
    receipts = [row['receipt'] for row in mission.worker_exploration['reservations'].values()]
    assert sum(row['status'] == 'reserved' for row in receipts) == 1
    assert len(prepare(exploration_profile, 'another-call')[0]) == 1
    control, challenger = event_for(prepared, 'compare', 0), event_for(prepared, 'compare', 1, '42')
    emit(control, 'start')
    emit(challenger, 'start')
    emit(challenger, 'stop')
    assert {row['model'] for row in WorkerPerformance.open_default().summaries('metrics')} == {'small'}
    emit(control, 'stop')
    scores = {row['model']: row['success_rate'] for row in WorkerPerformance.open_default().summaries('metrics')}
    assert scores == {'small': 0, 'large': 1}
    assert prepare(exploration_profile, 'next')[1][0]['model'] == 'large'
    ledger = ExperienceLedger.open_default()
    records = ledger.events('ordinary')
    pair = next(row for row in records if row['kind'] == 'worker.comparison.verified')
    proof = json.loads(ArtifactStore.open_default().read_bytes('ordinary', pair['payload']['result_artifact_id']))
    assert proof['score_delta'] == 1 and proof['control_score'] == 0
    emit(control, 'stop')
    emit(challenger, 'stop')
    assert ledger.events('ordinary') == records
    assert len(MissionStore.open_default().get('ordinary').worker_exploration['baselines']) == 4


@pytest.mark.parametrize('changed', ['snapshot_sha256', 'execution_budget_sha256'])
def test_noncomparable_pair_never_promotes_challenger(exploration_profile, changed):
    bootstrap(exploration_profile)
    prepared = prepare(exploration_profile, 'compare')
    for index in range(2):
        event = event_for(prepared, 'compare', index, '42' if index else '0')
        if index:
            event['execution_pair'][changed] = 'e' * 64
        emit(event, 'start')
        emit(event, 'stop')
    assert {row['model'] for row in WorkerPerformance.open_default().summaries('metrics')} == {'small'}
    assert not any(row['kind'] == 'worker.comparison.verified' for row in ExperienceLedger.open_default().events('ordinary'))


def test_unpinned_image_keeps_original_without_reservation(exploration_profile):
    home, _, _, config = exploration_profile
    config['delegation']['backends']['nara-measured']['scoped_terminal']['image'] = 'python:latest'
    (home / 'config.yaml').write_text(json.dumps(config))
    tasks, routes, _, _ = prepare(exploration_profile, 'unpinned')
    assert len(tasks) == 1 and 'execution_pair' not in routes[0]
    bound = verified_bound_specialist(tasks[0]['delegation_binding'], tasks[0])
    assert bound['exploration']['reason'] == 'digest_pinned_image_required'


def test_corrupt_pair_member_removes_both_pair_contributions(exploration_profile):
    bootstrap(exploration_profile)
    prepared = prepare(exploration_profile, 'compare')
    for index in range(2):
        event = event_for(prepared, 'compare', index, '42' if index else '0')
        emit(event, 'start')
        emit(event, 'stop')
    ledger = ExperienceLedger.open_default()
    proof_event = next(row for row in ledger.events('ordinary') if row['kind'] == 'worker.comparison.verified')
    artifacts = ArtifactStore.open_default()
    proof = json.loads(artifacts.read_bytes('ordinary', proof_event['payload']['result_artifact_id']))
    from pathlib import Path
    Path(artifacts.get('ordinary', proof['control_result']).location).write_text('{}')
    summaries = WorkerPerformance.open_default().summaries('metrics')
    assert len(summaries) == 1 and summaries[0]['model'] == 'small' and summaries[0]['sample_count'] == 3


def test_shorthand_context_becomes_task_local_before_pair_expansion(exploration_profile):
    bootstrap(exploration_profile)
    _, _, hook, config = exploration_profile
    env, caps = host_snapshot()
    original = {'goal': GOAL_A, 'context': 'exact public input', 'task_category': 'metrics',
                'execution': 'scoped_terminal', 'memory_ids': ['numbers'], 'required_tools': ['terminal']}
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id='shorthand',
                     execution_environment=env, execution_capabilities=caps, args=original)
    assert directive['action'] == 'modify'
    args = directive['args']
    assert 'context' not in args and len(args['tasks']) == 2
    for index, task in enumerate(args['tasks']):
        assert task['context'].startswith('exact public input')
        route = MeasuredDelegationProvider().route_task({**task, 'index': index}, config['delegation'])
        assert route['execution_pair']['source_task_index'] == 0


def test_policy_conflict_keeps_original_and_records_reason(exploration_profile):
    bootstrap(exploration_profile)
    home, _, _, config = exploration_profile
    config['delegation']['backends']['nara-measured']['exploration']['metrics']['max_fraction'] = .5
    (home / 'config.yaml').write_text(json.dumps(config))
    tasks, _, _, _ = prepare(exploration_profile, 'different-policy')
    assert len(tasks) == 1
    bound = verified_bound_specialist(tasks[0]['delegation_binding'], tasks[0])
    assert bound['exploration']['reason'] == 'mission_exploration_policy_conflict'
