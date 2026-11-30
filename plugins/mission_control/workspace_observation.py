"""Acknowledge a workspace stop only after its Office and outcome writes are durable."""

from contextlib import closing
import json

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import LeaseStatus
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.specialist_bindings import bound_execution, canonical, digest
from plugins.mission_control.store import MissionStore


def _office(kwargs, execution):
    actor = execution['identity']
    if any(kwargs.get(key) != actor.get(key) for key in ('parent_session_id', 'worker_id', 'child_session_id')):
        raise ValueError('Workspace stop identity differs from its native observation')
    mission = MissionStore.open_default().mission_for_task(actor['worker_id'])
    if mission is None:
        raise ValueError('Workspace stop has no canonical mission')
    worker = actor['worker_id']
    expected_spec = {'source': kwargs['worker_kind'], 'parent_session_id': actor['parent_session_id'],
        'worker_id': worker, 'child_session_id': actor.get('child_session_id'), 'parent_worker_id': kwargs.get('parent_worker_id')}
    status = kwargs.get('status')
    if execution.get('outcome', {}).get('status') != status:
        raise ValueError('Workspace stop statuses disagree')
    expected_state = {'completed': 'done', 'interrupted': 'cancelled', 'cancelled': 'cancelled',
        'failed': 'failed', 'error': 'failed', 'timeout': 'timeout', 'incomplete': 'incomplete'}.get(status, 'unknown')
    lease = mission.leases.get('delegate:' + worker, {})
    expected_lease = LeaseStatus.CANCELLED.value if expected_state == 'cancelled' else LeaseStatus.RELEASED.value
    if (mission.task_requests.get(worker, {}).get('spec') != expected_spec or mission.task_states.get(worker) != expected_state
            or lease.get('status') != expected_lease or lease.get('worker_id') != worker):
        raise ValueError('Workspace stop has not settled its canonical Office lease')
    return mission


def _outcome(mission, execution, bound):
    from plugins.mission_control.worker_outcomes import _connection, _read
    row_id = digest(canonical(execution['identity']))
    execution_sha = digest(canonical(execution))
    with closing(_connection()) as db:
        row = db.execute('SELECT mission_id,stop_artifact,result_artifact FROM outcomes WHERE id=?', (row_id,)).fetchone()
    if row is None or row[0] != mission.mission_id or row[1] != 'sha256:' + execution_sha or row[2] is None:
        raise ValueError('Workspace outcome has no durable matching completion receipt')
    artifacts = ArtifactStore.open_default()
    if _read(artifacts, mission.mission_id, row[1]) != execution:
        raise ValueError('Workspace stored stop differs from its acknowledgement')
    result = _read(artifacts, mission.mission_id, row[2])
    if (result['status'] not in ('graded', 'indeterminate') or result['identity'] != execution['identity']
            or result['execution_artifact_id'] != row[1] or result['evaluation'] != bound['evaluation']):
        raise ValueError('Workspace evaluation receipt differs from its execution')
    with closing(ExperienceLedger.open_default()._connect()) as db:
        event = db.execute('SELECT kind,status,payload_json FROM experience_events WHERE mission_id=? AND event_id=?',
                           (mission.mission_id, 'worker-outcome:' + row_id)).fetchone()
    if (event is None or event[0] != 'worker.outcome.' + result['status'] or event[1] != result['status']
            or json.loads(event[2]).get('result_artifact_id') != row[2]):
        raise ValueError('Workspace outcome is not yet published to its canonical ledger')


def acknowledge_workspace_stop(**kwargs):
    """Strict path: failures must reach the host instead of becoming a diagnostic-only return."""
    from plugins.mission_control.worker_outcomes import observe_worker_outcome
    execution = kwargs['execution']
    bound, _ = bound_execution(execution['observation_context']['binding_token'], execution['identity'])
    if bound.get('scoped_route', {}).get('scoped_execution', {}).get('version') != 2:
        raise ValueError('Workspace acknowledgement requires a frozen workspace route')
    mission = _office(kwargs, execution)
    if bound.get('evaluation'):
        observe_worker_outcome(**kwargs)
        _outcome(mission, execution, bound)
    return {'workspace_observation_ack': {'version': 1, 'execution_sha256': digest(canonical(execution))}}
