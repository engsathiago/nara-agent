"""Link independently graded native workers without inventing comparable executions."""

from contextlib import closing
import re

from plugins.mission_control.specialist_bindings import canonical
from plugins.mission_control.store import MissionStore, MissionStoreError


def observed_pair(execution, bound):
    expected = (bound.get('scoped_route') or {}).get('execution_pair')
    actual = execution.get('execution_pair')
    if expected is None:
        if actual is not None:
            raise ValueError('Unexpected worker comparison')
        return None
    if (not isinstance(actual, dict) or set(actual) != set(expected) | {'snapshot_sha256', 'execution_budget_sha256'}
            or any(actual.get(key) != value for key, value in expected.items())
            or any(re.fullmatch(r'[0-9a-f]{64}', str(actual.get(key))) is None
                   for key in ('snapshot_sha256', 'execution_budget_sha256'))):
        raise ValueError('Worker comparison lacks its frozen snapshot and budget evidence')
    return actual


def record_start(db, execution_id, execution, bound):
    pair = observed_pair(execution, bound)
    if pair:
        db.execute('CREATE TABLE IF NOT EXISTS comparison_members '
                   '(pair_id TEXT NOT NULL, role TEXT NOT NULL, outcome_id TEXT NOT NULL UNIQUE, PRIMARY KEY(pair_id,role))')
        previous = db.execute('SELECT outcome_id FROM comparison_members WHERE pair_id=? AND role=?',
                              (pair['id'], pair['role'])).fetchone()
        if previous and previous[0] != execution_id:
            raise ValueError('Comparison participant identity changed')
        db.execute('INSERT OR IGNORE INTO comparison_members VALUES (?,?,?)', (pair['id'], pair['role'], execution_id))
    if pair is None or pair['role'] == 'control':
        MissionStore.open_default().record_worker_baseline(bound['evaluation']['mission_id'],
            worker_id=execution['identity']['worker_id'], binding_token=bound['binding_token'])


def _members(pair_id):
    from plugins.mission_control.worker_outcomes import _connection
    with closing(_connection()) as db:
        db.execute('CREATE TABLE IF NOT EXISTS comparison_members '
                   '(pair_id TEXT NOT NULL, role TEXT NOT NULL, outcome_id TEXT NOT NULL UNIQUE, PRIMARY KEY(pair_id,role))')
        rows = db.execute('SELECT m.role,o.mission_id,o.result_artifact FROM comparison_members m '
                          'JOIN outcomes o ON o.id=m.outcome_id WHERE m.pair_id=?', (pair_id,)).fetchall()
    if len(rows) != 2 or {row[0] for row in rows} != {'control', 'challenger'} or any(row[2] is None for row in rows):
        raise ValueError('Comparison has no two independently graded deliveries')
    return {row[0]: (row[1], row[2]) for row in rows}


def verify_comparison(artifacts, pair_id):
    from plugins.mission_control.worker_performance import verify_outcome
    from plugins.mission_control.worker_outcomes import _read
    members = _members(pair_id)
    if members['control'][0] != members['challenger'][0]:
        raise ValueError('Comparison participants belong to different missions')
    rows = {role: verify_outcome(artifacts, mission, result, require_comparison=False)
            for role, (mission, result) in members.items()}
    if any(row is None for row in rows.values()):
        raise ValueError('Comparison contains an ungraded delivery')
    executions = {role: _read(artifacts, members[role][0], row['execution_artifact_id']) for role, row in rows.items()}
    left, right = executions['control'], executions['challenger']
    a, b = left['execution_pair'], right['execution_pair']
    common = ('version', 'id', 'source_task_index', 'original_context_sha256', 'snapshot_sha256', 'execution_budget_sha256')
    if (a['id'] != pair_id or a['role'] != 'control' or b['role'] != 'challenger'
            or any(a[key] != b[key] for key in common)
            or left['input']['goal_sha256'] != right['input']['goal_sha256']
            or left['execution_environment'] != right['execution_environment']
            or rows['control']['evaluation'] != rows['challenger']['evaluation']):
        raise ValueError('Comparison inputs, oracle, or execution conditions differ')
    runtime_fields = ('kind', 'max_iterations', 'worker_profile', 'tools', 'tools_schema_sha256', 'callable_surface')
    if any(left['runtime'].get(key) != right['runtime'].get(key) for key in runtime_fields):
        raise ValueError('Comparison worker capabilities or budgets differ')
    surfaces = lambda value: {canonical({key: attempt[key] for key in ('tools', 'tools_schema_sha256')})
                              for attempt in value['route']['attempts']}
    if surfaces(left) != surfaces(right):
        raise ValueError('Comparison request tool surfaces differ')
    from plugins.mission_control.specialist_bindings import bound_execution
    bound, _ = bound_execution(left['observation_context']['binding_token'], left['identity'])
    challenger, _ = bound_execution(right['observation_context']['binding_token'], right['identity'])
    receipt = bound['exploration']
    if challenger['exploration'] != receipt or receipt['status'] != 'reserved' or receipt['reservation_id'] != pair_id:
        raise ValueError('Comparison has no matching durable reservation')
    mission = MissionStore.open_default().get(members['control'][0])
    reservation = mission.worker_exploration['reservations'][pair_id]
    if reservation['receipt'] != receipt or reservation['request']['participant_configuration_keys'] != [
            rows['control']['configuration_key'], rows['challenger']['configuration_key']]:
        raise ValueError('Comparison differs from canonical mission admission')
    return {'version': 1, 'id': pair_id, 'mission_id': members['control'][0], 'status': 'verified',
            'control_result': members['control'][1], 'challenger_result': members['challenger'][1],
            'snapshot_sha256': a['snapshot_sha256'], 'execution_budget_sha256': a['execution_budget_sha256'],
            'rubric_hash': rows['control']['evaluation']['rubric_hash'],
            'control_score': rows['control']['score'], 'challenger_score': rows['challenger']['score'],
            'score_delta': rows['challenger']['score'] - rows['control']['score']}


def publish_comparison(execution, artifacts):
    pair = execution.get('execution_pair')
    if pair is None:
        return
    try:
        proof = verify_comparison(artifacts, pair['id'])
    except (ValueError, KeyError, TypeError, OSError, MissionStoreError):
        return  # Individual grades remain inspectable; incomplete pairs earn no routing advantage.
    from plugins.mission_control.worker_outcomes import _put
    from plugins.mission_control.ledger import ExperienceLedger
    artifact = _put(artifacts, proof['mission_id'], proof, 'worker-comparison-result')
    ExperienceLedger.open_default().record(kind='worker.comparison.verified', event_id='worker-comparison:' + pair['id'],
        mission_id=proof['mission_id'], status='verified', payload={'comparison_id': pair['id'], 'result_artifact_id': artifact})
