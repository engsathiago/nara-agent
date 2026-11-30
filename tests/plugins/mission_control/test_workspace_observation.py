"""Native workspace acknowledgements cover canonical writes, including interrupted feedback."""

import pytest

from plugins.mission_control.joint_capabilities import effective_tools
from plugins.mission_control.learning_runner import ProcessEvaluator
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import canonical, digest
from plugins.mission_control.store import MissionStore
from tests.plugins.mission_control.test_joint_selection import GOAL_C, prepare
from tests.plugins.mission_control.test_worker_deliveries import CONTRACT, bundle
from tests.plugins.mission_control.test_worker_outcomes import emit, observation
from tests.plugins.mission_control.test_workspace_routing import snapshot, workspace_profile as profile_fixture


@pytest.fixture
def workspace_profile(tmp_path, monkeypatch):
    return profile_fixture.__wrapped__(tmp_path, monkeypatch)


def execution(profile):
    task, route, env, caps = prepare(profile, 'ack', GOAL_C, required=('read_file',),
        execution='scoped_workspace', snapshot=snapshot())
    event = observation(task, route, 'ack', environment=env)
    event['execution_capabilities'] = caps
    names = sorted(effective_tools(route, caps))
    event['runtime'].update(tools=names, callable_surface={'status': 'known', 'tools': names, 'tools_schema_sha256': 'b' * 64},
        workspace_execution={'version': 1, 'input_manifest_sha256': route['scoped_execution']['workspace']['input_manifest_sha256'],
            'output_contract_sha256': digest(canonical(CONTRACT)), 'budgets': route['scoped_execution']['budgets']})
    event['route']['attempts'][0]['tools'] = names
    emit(event, 'start')
    request = {'version': 1, 'identity': {key: value for key, value in event['identity'].items() if key != 'child_session_id'},
        'observation_context': route['observation_context'], 'execution': route['scoped_execution'], 'plan_sha256': digest('ack')}
    event['workspace_delivery'] = MeasuredDelegationProvider().commit_workspace_delivery(bundle(request), {})
    return event


@pytest.mark.parametrize('failure', ['before_outcome', 'after_result'])
def test_stop_recovery_ack_waits_for_office_result_and_ledger_without_regrading(workspace_profile, monkeypatch, failure):
    import plugins.mission_control.worker_outcomes as outcomes
    event = execution(workspace_profile)
    calls, original_evaluate = [], ProcessEvaluator.__call__
    def evaluate(self, candidate, case):
        calls.append(case)
        return original_evaluate(self, candidate, case)
    monkeypatch.setattr(ProcessEvaluator, '__call__', evaluate)
    target = 'observe_worker_outcome' if failure == 'before_outcome' else '_publish'
    original = getattr(outcomes, target)
    def interrupted(*_, **__):
        raise OSError('simulated feedback interruption')
    monkeypatch.setattr(outcomes, target, interrupted)
    with pytest.raises(OSError, match='feedback interruption'):
        emit(event, 'stop')
    mission = MissionStore.open_default().get('ordinary')
    assert mission.task_states['worker-ack'] == 'done'
    assert mission.leases['delegate:worker-ack']['status'] == 'released'
    assert len(calls) == int(failure == 'after_result')
    assert not any(row['kind'] == 'worker.outcome.graded' for row in ExperienceLedger.open_default().events('ordinary'))
    monkeypatch.setattr(outcomes, target, original)
    expected = {'workspace_observation_ack': {'version': 1, 'execution_sha256': digest(canonical(event))}}
    assert emit(event, 'stop') == expected
    assert len(calls) == 1
    events = ExperienceLedger.open_default().events('ordinary')
    assert sum(row['kind'] == 'worker.outcome.graded' for row in events) == 1
    assert emit(event, 'stop') == expected
    assert len(calls) == 1 and ExperienceLedger.open_default().events('ordinary') == events


def test_interrupted_evaluator_admission_never_gets_ack_or_an_automatic_retry(workspace_profile, monkeypatch):
    event = execution(workspace_profile)
    class ProcessReset(BaseException):
        pass
    calls = []
    def reset(*_):
        calls.append('admitted')
        raise ProcessReset()
    monkeypatch.setattr(ProcessEvaluator, '__call__', reset)
    with pytest.raises(ProcessReset):
        emit(event, 'stop')
    with pytest.raises(ValueError, match='no durable matching completion'):
        emit(event, 'stop')
    assert calls == ['admitted']
    assert not any(row['kind'] == 'worker.outcome.graded' for row in ExperienceLedger.open_default().events('ordinary'))


def test_ack_does_not_hide_missing_office_settlement(workspace_profile, monkeypatch):
    import plugins.mission_control.delegate_workers as workers
    event = execution(workspace_profile)
    monkeypatch.setattr(workers, '_observe_delegate_worker', lambda **_: None)
    with pytest.raises(ValueError, match='canonical Office lease'):
        emit(event, 'stop')
    assert MissionStore.open_default().get('ordinary').task_states['worker-ack'] == 'running'
