"""Ordinary dispatch outcomes are independently graded and reused only within their configuration."""

import hashlib
import json
import sqlite3

import pytest

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.delegate_workers import observe_delegate_worker
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import digest
from plugins.mission_control.store import MissionStore
from plugins.mission_control.worker_performance import WorkerPerformance
from tests.plugins.mission_control.test_specialist_dispatch import dispatch_profile as profile_fixture


def host_environment(**changed):
    components = {name: digest('stable-' + name) for name in (
        'toolsets_sha256', 'tools_sha256', 'prefill_sha256', 'instruction_prefix_sha256',
        'delegation_context_sha256')}
    components.update(changed)
    return {'version': 1, 'status': 'known', 'sha256': digest(json.dumps(components, sort_keys=True, separators=(',', ':'))),
            'components': components}


DEFAULT_ENVIRONMENT = host_environment()


@pytest.fixture
def outcome_profile(tmp_path, monkeypatch):
    home, catalog, hook = profile_fixture.__wrapped__(tmp_path, monkeypatch)
    grader = tmp_path / 'grader.py'
    grader.write_text('''import json, pathlib, sys
request = json.load(sys.stdin)
case = request['case']
score = float(case['outcome']['summary'] == str(case['oracle']['answer']))
pathlib.Path('proof.json').write_text(json.dumps({'score':score,'request':request}))
print(json.dumps({'score':score, 'artifact_paths':['proof.json']}))
''')
    oracle = tmp_path / 'oracle.json'
    oracle.write_text('{"answer": 42}')
    config = json.loads((home / 'config.yaml').read_text())
    config['delegation'] = {'backend': 'nara-measured', 'max_iterations': 4,
        'backends': {'nara-measured': {
            'routes': [{'provider': 'custom', 'model': model, 'base_url': 'http://127.0.0.1:11434/v1',
                        'worker_profile': {'version': 1, 'toolsets': ['terminal'], 'max_iterations': 4},
                        'capabilities': {'supports_tools': True, 'supports_reasoning': reasoning,
                                         'context_window': capacity}}
                       for model, reasoning, capacity in [('small', True, 32000), ('large', False, 64000)]],
            'outcome_evaluators': {'metrics': {'version': 1, 'evaluator_path': str(grader),
                'sha256': hashlib.sha256(grader.read_bytes()).hexdigest(), 'criterion': 'exact-answer',
                'pass_score': 1, 'timeout_seconds': 3, 'oracle_path': str(oracle)}}}}}
    (home / 'config.yaml').write_text(json.dumps(config))
    store = MissionStore.open_default()
    store.create(Mission(mission_id='ordinary', objective='Handle actual requests',
                         completion_criteria=['exact-answer'], goal_ref={'session_id': 'parent'}))
    return home, catalog, hook, config


def prepare(profile, call, *, minimum=0, goal='analise planilha e dashboard', environment=DEFAULT_ENVIRONMENT):
    _, _, hook, config = profile
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id=call,
                     execution_environment=environment, args={'tasks': [{'goal': goal, 'context': 'input only',
                                            'task_category': 'metrics', 'min_context': minimum}]})
    assert directive['action'] == 'modify', directive
    task = {**directive['args']['tasks'][0], 'index': 0}
    route = MeasuredDelegationProvider().route_task(task, config['delegation'])
    return task, route


def observation(task, route, call, answer='42', environment=DEFAULT_ENVIRONMENT, **mutations):
    identity = {'parent_session_id': 'parent', 'tool_call_id': call, 'task_index': 0,
                'worker_id': 'worker-' + call, 'child_session_id': 'child-' + call}
    execution = {'version': 1, 'identity': identity, 'execution_environment': environment, 'observation_context': route['observation_context'],
        'input': {'goal_sha256': digest(task['goal']), 'context_sha256': digest(task.get('context') or '')},
        'runtime': {'kind': 'subagent', 'max_iterations': 4, 'worker_profile': route['worker_profile'],
                    'tools': ['terminal'], 'tools_schema_sha256': 'b' * 64, 'tools_basis': 'actual'},
        'route': {'planned': {'model': route['model'], 'provider': route['provider']},
                  'provenance': 'observed_attempts', 'truncated': False,
                  'attempts': [{'request_id': call, 'model': route['model'], 'provider': route['provider'],
                                'endpoint_sha256': digest(route['base_url']), 'status': 'response',
                                'response_model': route['model'], 'served_model': None,
                                'tools': ['terminal'], 'tools_schema_sha256': 'b' * 64}]},
        'outcome': {'status': 'completed', 'exit_reason': 'completed', 'summary': answer,
                    'summary_sha256': digest(answer), 'summary_bytes': len(answer.encode()),
                    'summary_truncated': False, 'summary_redacted': False, 'duration_ms': 100,
                    'usage': {}, 'cost_usd': None, 'cost_status': 'unknown'}}
    execution.update(mutations)
    return execution


def emit(execution, phase):
    identity = execution['identity']
    return observe_delegate_worker(phase=phase, parent_session_id=identity['parent_session_id'],
        child_session_id=identity['child_session_id'], worker_id=identity['worker_id'], worker_kind='delegate',
        status='completed' if phase == 'stop' else None,
        model=execution['route']['planned']['model'], provider=execution['route']['planned']['provider'],
        execution={**execution, 'outcome': None} if phase == 'start' else execution)


def run(profile, call, *, minimum=0, answer='42'):
    task, route = prepare(profile, call, minimum=minimum)
    execution = observation(task, route, call, answer)
    emit(execution, 'start')
    emit(execution, 'stop')
    return task, route, execution


def test_independent_ordinary_grades_change_next_model_and_preserve_frozen_replay(outcome_profile):
    _, first, _failure = run(outcome_profile, 'first', answer='0')
    assert first['model'] == 'small'
    _, second, success = run(outcome_profile, 'second', minimum=64000)
    assert second['model'] == 'large'
    rows = WorkerPerformance.open_default().summaries('metrics')
    assert {(row['model'], row['success_rate']) for row in rows} == {('small', 0), ('large', 1)}
    third_task, third = prepare(outcome_profile, 'third')
    assert third['model'] == 'large'
    assert third['label'].endswith('100.0% within matching configuration')
    replay_task, replay = prepare(outcome_profile, 'first')
    assert replay['model'] == 'small'
    assert replay_task['delegation_binding'] != third_task['delegation_binding']
    events = ExperienceLedger.open_default().events('ordinary')
    emit(success, 'stop')
    assert ExperienceLedger.open_default().events('ordinary') == events
    assert not any(event['kind'] == 'model.benchmark.verified' for event in events)
    prepared = json.dumps(third_task)
    assert 'oracle' not in prepared and 'grader.py' not in prepared and 'answer' not in prepared


def test_unmatched_specialist_still_evaluates_actual_result(outcome_profile):
    task, route = prepare(outcome_profile, 'unmatched', goal='Reply HELLO')
    execution = observation(task, route, 'unmatched')
    emit(execution, 'start')
    emit(execution, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics')[0]['success_rate'] == 1


def test_missing_duration_never_wins_latency_tiebreak_by_omission(outcome_profile):
    for call, minimum, duration in [('timed', 0, 100), ('recovered', 64000, None), ('fast', 64000, 0)]:
        task, route = prepare(outcome_profile, call, minimum=minimum)
        execution = observation(task, route, call)
        execution['outcome']['duration_ms'] = duration
        emit(execution, 'start')
        emit(execution, 'stop')
    rows = {row['model']: row for row in WorkerPerformance.open_default().summaries('metrics')}
    assert rows['large']['mean_duration_ms'] == 0
    assert rows['large']['timed_sample_count'] == rows['large']['unknown_duration_count'] == 1
    assert rows['large']['sample_count'] == 2 and rows['large']['success_rate'] == 1
    from plugins.mission_control.worker_performance import routing_performance
    assert routing_performance(rows['large'])['mean_duration_ms'] is None
    assert routing_performance(rows['small'])['mean_duration_ms'] == 100
    _, route = prepare(outcome_profile, 'next')
    assert route['model'] == 'small'


@pytest.mark.parametrize('mutation', ['truncated', 'redacted', 'hash', 'response_model', 'unknown'])
def test_incomplete_or_unattributed_delivery_never_gets_a_grade(outcome_profile, mutation):
    task, route = prepare(outcome_profile, mutation)
    execution = observation(task, route, mutation)
    emit(execution, 'start')
    targets = {
        'truncated': (execution['outcome'], 'summary_truncated', True),
        'redacted': (execution['outcome'], 'summary_redacted', True),
        'hash': (execution['outcome'], 'summary', 'changed'),
        'response_model': (execution['route']['attempts'][0], 'response_model', 'another-model'),
        'unknown': (execution['route'], 'provenance', 'unknown'),
    }
    target, key, value = targets[mutation]
    target[key] = value
    emit(execution, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics') == []
    events = ExperienceLedger.open_default().events('ordinary')
    assert any(event['kind'] == 'worker.outcome.indeterminate' for event in events)


def test_corrupt_output_artifact_removes_routing_advantage(outcome_profile):
    run(outcome_profile, 'graded')
    assert WorkerPerformance.open_default().summaries('metrics')
    event = next(row for row in ExperienceLedger.open_default().events('ordinary') if row['kind'] == 'worker.outcome.graded')
    artifacts = ArtifactStore.open_default()
    result = json.loads(artifacts.read_bytes('ordinary', event['payload']['result_artifact_id']))
    output = artifacts.get('ordinary', result['execution_artifact_id'])
    from pathlib import Path
    Path(output.location).write_text('{}')
    assert WorkerPerformance.open_default().summaries('metrics') == []


def test_pending_evaluation_is_inspectable_and_never_automatically_retried(outcome_profile):
    home, _, _, _ = outcome_profile
    task, route = prepare(outcome_profile, 'interrupted')
    execution = observation(task, route, 'interrupted')
    emit(execution, 'start')
    with sqlite3.connect(home / 'plugin-data/mission-control/worker-outcomes.db') as db:
        db.execute("UPDATE outcomes SET stop_artifact='interrupted-evaluation-intent'")
    emit(execution, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics') == []
    # No second evaluation admission is permitted, even when no final grade exists.
    with sqlite3.connect(home / 'plugin-data/mission-control/worker-outcomes.db') as db:
        assert db.execute('SELECT result_artifact FROM outcomes').fetchone()[0] is None


def test_frozen_rubric_and_configuration_changes_do_not_rewrite_prior_dispatch(outcome_profile):
    home, _, _, config = outcome_profile
    task, route = prepare(outcome_profile, 'before-change')
    config['delegation']['max_iterations'] = 3
    (home / 'config.yaml').write_text(json.dumps(config))
    with pytest.raises(ValueError, match='configuration/runtime changed'):
        MeasuredDelegationProvider().route_task(task, config['delegation'])
    assert route['model'] == 'small'


def test_result_publication_recovers_after_ledger_gap_without_regrading(outcome_profile):
    home, _, _, _ = outcome_profile
    _, _, execution = run(outcome_profile, 'publication-gap')
    ledger = ExperienceLedger.open_default()
    event = next(row for row in ledger.events('ordinary') if row['kind'] == 'worker.outcome.graded')
    with sqlite3.connect(ledger.path) as db:
        db.execute('DELETE FROM experience_events WHERE event_id=?', (event['event_id'],))
    emit(execution, 'stop')
    recovered = next(row for row in ledger.events('ordinary') if row['kind'] == 'worker.outcome.graded')
    assert recovered['payload'] == event['payload']
    with sqlite3.connect(home / 'plugin-data/mission-control/worker-outcomes.db') as db:
        assert db.execute('SELECT count(*) FROM outcomes WHERE result_artifact IS NOT NULL').fetchone()[0] == 1
    assert WorkerPerformance.open_default().summaries('metrics')[0]['sample_count'] == 1


def test_evaluator_process_failure_preserves_indeterminate_receipt(outcome_profile):
    home, _, _, config = outcome_profile
    from pathlib import Path
    rubric = config['delegation']['backends']['nara-measured']['outcome_evaluators']['metrics']
    path = Path(rubric['evaluator_path'])
    path.write_text('raise RuntimeError("grader cannot check this output")\n')
    rubric['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
    (home / 'config.yaml').write_text(json.dumps(config))
    run(outcome_profile, 'failed-grader')
    event = next(row for row in ExperienceLedger.open_default().events('ordinary')
                 if row['kind'] == 'worker.outcome.indeterminate')
    artifacts = ArtifactStore.open_default()
    result = json.loads(artifacts.read_bytes('ordinary', event['payload']['result_artifact_id']))
    assert result['failure_artifact_id']
    assert 'score' not in result
    assert WorkerPerformance.open_default().summaries('metrics') == []


def test_scoped_routing_uses_same_contract_without_disclosing_oracle(outcome_profile):
    home, _, hook, config = outcome_profile
    config['delegation']['backends']['nara-measured']['scoped_terminal'] = {
        'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/fixture.sock'}
    (home / 'config.yaml').write_text(json.dumps(config))
    prepared = hook(tool_name='delegate_task', session_id='parent', tool_call_id='scoped-contract',
        execution_environment=DEFAULT_ENVIRONMENT, args={'tasks': [{'goal': 'analise planilha', 'task_category': 'metrics',
        'execution': 'scoped_terminal', 'memory_ids': ['assigned-record']}]})
    assert prepared['action'] == 'modify', prepared
    task = {**prepared['args']['tasks'][0], 'index': 0}
    route = MeasuredDelegationProvider().route_task(task, config['delegation'])
    assert route['scoped_execution']['memory_ids'] == ['assigned-record']
    assert set(route['observation_context']) == {'version', 'binding_token'}
    execution = observation(task, route, 'scoped-contract')
    execution['runtime']['kind'] = 'scoped_memory'
    emit(execution, 'start')
    emit(execution, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics')[0]['sample_count'] == 1


def test_runtime_surface_variants_are_visible_but_never_pooled_for_ranking(outcome_profile):
    run(outcome_profile, 'surface-a')
    task, route = prepare(outcome_profile, 'surface-b')
    execution = observation(task, route, 'surface-b')
    execution['route']['attempts'][0]['tools_schema_sha256'] = 'c' * 64
    emit(execution, 'start')
    emit(execution, 'stop')
    summaries = WorkerPerformance.open_default().summaries('metrics')
    assert len(summaries) == 2
    assert all(row['sample_count'] == 1 and not row['routing_eligible'] for row in summaries)


def test_known_model_cost_remains_distinct_from_unknown_and_estimated_costs(outcome_profile):
    task, route = prepare(outcome_profile, 'priced')
    execution = observation(task, route, 'priced')
    execution['outcome'].update(cost_usd=0.25, cost_status='actual')
    emit(execution, 'start')
    emit(execution, 'stop')
    measured = WorkerPerformance.open_default().summaries('metrics')[0]
    assert measured['mean_cost_usd'] == 0.25 and measured['priced_sample_count'] == 1
    run(outcome_profile, 'unpriced')
    mixed = WorkerPerformance.open_default().summaries('metrics')[0]
    assert mixed['mean_cost_usd'] is None and mixed['priced_sample_count'] == 1
    task, route = prepare(outcome_profile, 'estimated')
    execution = observation(task, route, 'estimated')
    execution['outcome'].update(cost_usd=0.1, cost_status='estimated')
    emit(execution, 'start')
    emit(execution, 'stop')
    all_costs = WorkerPerformance.open_default().summaries('metrics')[0]
    assert all_costs['cost_status_counts'] == {'actual': 1, 'unknown': 1, 'estimated': 1}
    assert all_costs['mean_cost_usd'] is None
    assert all_costs['rate_basis'] == 'independently_graded_deliveries_only'


@pytest.mark.parametrize('component', ['toolsets_sha256', 'tools_sha256', 'prefill_sha256'])
def test_changed_parent_environment_cannot_borrow_history_before_new_worker_runs(outcome_profile, component):
    run(outcome_profile, 'environment-first', answer='0')
    run(outcome_profile, 'environment-second', minimum=64000)
    _, learned = prepare(outcome_profile, 'environment-learned')
    assert learned['model'] == 'large'
    changed = host_environment(**{component: digest('different-parent-state')})
    _, cold = prepare(outcome_profile, 'environment-new', environment=changed)
    assert cold['model'] == 'small'
    _, _, hook, _ = outcome_profile
    replay = hook(tool_name='delegate_task', session_id='parent', tool_call_id='environment-learned',
        execution_environment=changed, args={'tasks': [{'goal': 'analise planilha e dashboard', 'context': 'input only',
                                                      'task_category': 'metrics', 'min_context': 0}]})
    assert replay['action'] == 'error' and 'changed' in replay['message']


@pytest.mark.parametrize('environment', [None, {'version': 1, 'status': 'unknown', 'sha256': None, 'components': {}}])
def test_missing_host_environment_is_observable_but_cannot_influence_routing(outcome_profile, environment):
    task, route = prepare(outcome_profile, 'unknown-parent', minimum=64000, environment=environment)
    execution = observation(task, route, 'unknown-parent', environment=environment)
    emit(execution, 'start')
    emit(execution, 'stop')
    rows = WorkerPerformance.open_default().summaries('metrics')
    assert rows[0]['mean_score'] == 1 and not rows[0]['routing_eligible']
    _, next_route = prepare(outcome_profile, 'unknown-parent-next', environment=environment)
    assert next_route['model'] == 'small'


def test_observed_parent_environment_must_match_frozen_contract(outcome_profile):
    task, route = prepare(outcome_profile, 'parent-changed')
    execution = observation(task, route, 'parent-changed')
    emit(execution, 'start')
    execution['execution_environment'] = host_environment(prefill_sha256=digest('changed'))
    emit(execution, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics') == []
    assert any(event['kind'] == 'worker.outcome.rejected'
               for event in ExperienceLedger.open_default().events('ordinary'))


def test_unevaluated_legacy_binding_replay_ignores_new_host_envelope(outcome_profile):
    _, _, hook, _ = outcome_profile
    args = {'tasks': [{'goal': 'analise planilha e dashboard', 'context': 'input only'}]}
    legacy = hook(tool_name='delegate_task', args=args, session_id='parent', tool_call_id='legacy')
    assert legacy['action'] == 'modify'
    new_host = hook(tool_name='delegate_task', args=args, session_id='parent', tool_call_id='legacy',
                    execution_environment=DEFAULT_ENVIRONMENT)
    assert new_host == legacy
