"""Configuration-specific ordinary outcomes, distinct from controlled model benchmarks."""

from collections import Counter, defaultdict
import json
import hashlib
import math

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.outcome_contracts import MAX_ARTIFACT_BYTES, known_execution_environment
from plugins.mission_control.specialist_bindings import bound_execution, canonical, digest
from plugins.mission_control.store import MissionStore, MissionStoreError
from plugins.mission_control.worker_outcomes import MAX_EVALUATION_REQUEST_BYTES, validate_execution


def verify_outcome(artifacts, mission_id, result_id, *, require_comparison=True):
    def read(identity):
        return json.loads(artifacts.read_bytes_bounded(mission_id, identity, max_bytes=MAX_ARTIFACT_BYTES))
    result = read(result_id)
    if result['status'] != 'graded':
        return None
    execution = read(result['execution_artifact_id'])
    start = read(result['start_artifact_id'])
    if any(start.get(key) != execution.get(key) for key in ('identity', 'input', 'observation_context', 'execution_environment', 'execution_capabilities', 'execution_pair')):
        raise ValueError('Outcome start evidence differs from its completion')
    from plugins.mission_control.worker_outcomes import _connection
    from contextlib import closing
    with closing(_connection()) as db:
        stored = db.execute('SELECT start_artifact,stop_artifact,result_artifact FROM outcomes WHERE id=?',
                            (result['execution_id'],)).fetchone()
    if stored != (result['start_artifact_id'], result['execution_artifact_id'], result_id):
        raise ValueError('Outcome does not match its durable evaluation admission')
    bound, task = bound_execution(execution['observation_context']['binding_token'], execution['identity'])
    if (result['identity'] != execution['identity'] or result['evaluation'] != bound['evaluation']
            or result['configuration_key'] != bound['configuration_key']
            or bound['evaluation']['mission_id'] != mission_id):
        raise ValueError('Worker outcome does not match frozen execution')
    route = validate_execution(execution, bound, task)
    from plugins.mission_control.outcome_contracts import configuration_key
    if configuration_key(bound, route) != result['configuration_key']:
        raise ValueError('Worker configuration fingerprint changed')
    if result['provider'] != route['provider'] or result['model'] != route['model']:
        raise ValueError('Worker outcome route changed')
    request = json.loads(artifacts.read_bytes_bounded(mission_id, result['request_artifact_id'], max_bytes=MAX_EVALUATION_REQUEST_BYTES))
    case = request['case']
    if (request.get('candidate') is not None or case['execution'] != execution
            or case['outcome'] != execution['outcome']
            or case['task'] != {'goal': task['goal'], 'context': task.get('context') or '', 'category': task.get('task_category')}):
        raise ValueError('Worker evaluator input does not match actual delivery')
    from plugins.mission_control.outcome_contracts import read_contract
    _, _, oracle = read_contract(bound['evaluation'])
    if case['oracle'] != oracle:
        raise ValueError('Worker evaluator oracle differs from frozen contract')
    if route.get('scoped_execution', {}).get('version') == 2:
        from plugins.mission_control.worker_deliveries import evaluation_artifacts
        if case['artifacts'] != evaluation_artifacts(artifacts, mission_id, execution):
            raise ValueError('Worker evaluator did not receive the authorized workspace delivery')
    for item in case['artifacts']:
        import base64
        content = artifacts.read_bytes_bounded(mission_id, item['artifact_id'], max_bytes=1024 * 1024)
        if base64.b64encode(content).decode() != item['content_base64']:
            raise ValueError('Worker evaluator artifact input changed')
    if (not result['evidence_artifact_ids'] or type(result['score']) not in (int, float)
            or not 0 <= result['score'] <= 1
            or result['passed'] != (result['score'] >= bound['evaluation']['rubric']['pass_score'])):
        raise ValueError('Worker evaluator score is invalid')
    raw = read(result['evaluator_result_artifact_id'])
    response = raw['response']
    if (raw['request_artifact_id'] != result['request_artifact_id']
            or raw['evaluator_sha256'] != bound['evaluation']['rubric']['evaluator_sha256']
            or response['score'] != result['score']
            or ['sha256:' + item['sha256'] for item in response['evidence']] != result['evidence_artifact_ids']):
        raise ValueError('Outcome differs from its independent evaluator response')
    for evidence in result['evidence_artifact_ids']:
        artifacts.read_bytes_bounded(mission_id, evidence, max_bytes=10_000_000)
    if require_comparison and execution.get('execution_pair') is not None:
        from plugins.mission_control.worker_comparisons import verify_comparison
        verify_comparison(artifacts, execution['execution_pair']['id'])
    runtime = execution['runtime']
    actual = {key: runtime.get(key) for key in ('kind', 'max_iterations', 'worker_profile', 'tools',
                                                'tools_schema_sha256', 'tools_basis', 'callable_surface', 'workspace_execution')}
    actual['attempt_routes'] = sorted({canonical({key: item.get(key) for key in
        ('model', 'provider', 'endpoint_sha256', 'response_model', 'served_model', 'tools', 'tools_schema_sha256')})
        for item in execution['route']['attempts']})
    return {**result, 'result_artifact_id': result_id, 'runtime_key': digest(canonical(actual)), 'outcome': execution['outcome'],
            'execution_environment': bound.get('execution_environment')}


class WorkerPerformance:
    def __init__(self, missions, ledger, artifacts):
        self.missions, self.ledger, self.artifacts = missions, ledger, artifacts

    @classmethod
    def open_default(cls):
        return cls(MissionStore.open_default(), ExperienceLedger.open_default(), ArtifactStore.open_default())

    def summaries(self, category):
        groups = defaultdict(list)
        for mission in self.missions.list():
            for event in self.ledger.events(mission.mission_id):
                if event['kind'] != 'worker.outcome.graded' or event['payload'].get('category') != category:
                    continue
                try:
                    row = verify_outcome(self.artifacts, mission.mission_id, event['payload']['result_artifact_id'])
                except (ValueError, KeyError, TypeError, OSError, MissionStoreError):
                    continue  # Corrupt/stale receipts never retain a routing advantage.
                if row is not None:
                    row['mission_id'] = mission.mission_id
                    groups[(row['configuration_key'], row['runtime_key'])].append(row)
        variants = defaultdict(int)
        for key, _ in groups:
            variants[key] += 1
        return [_summary(category, key, runtime, rows, variants[key] == 1)
                for (key, runtime), rows in sorted(groups.items())]

    def inspect(self, category=None):
        records = []
        for mission in self.missions.list():
            for event in self.ledger.events(mission.mission_id):
                if not event['kind'].startswith('worker.outcome.'):
                    continue
                if category and event['payload'].get('category') != category:
                    continue
                records.append({key: event[key] for key in ('event_id', 'mission_id', 'task_id', 'kind', 'status', 'payload')})
        from plugins.mission_control.worker_outcomes import _connection
        from contextlib import closing
        with closing(_connection()) as db:
            pending = [{'execution_id': row[0], 'mission_id': row[1], 'worker_id': row[2],
                        'status': 'admitted_without_completion_receipt', 'automatic_retry': False}
                       for row in db.execute('SELECT id,mission_id,worker_id FROM outcomes '
                                             'WHERE stop_artifact IS NOT NULL AND result_artifact IS NULL')]
        return {'records': records, 'pending': pending,
                'summaries': self.summaries(category) if category else []}


def _summary(category, key, runtime, rows, eligible):
    costs = [row['outcome'].get('cost_usd') for row in rows if row['outcome'].get('cost_status') == 'actual']
    costs = [cost for cost in costs if type(cost) in (int, float) and cost >= 0]
    durations = [row['outcome'].get('duration_ms') for row in rows]
    durations = [duration for duration in durations if type(duration) in (int, float) and math.isfinite(duration) and duration >= 0]
    evidence = [{'mission_id': row['mission_id'], 'result_artifact_id': row['result_artifact_id']} for row in rows]
    return {'source': 'ordinary-worker-outcomes', 'category': category, 'configuration_key': key,
            'runtime_key': runtime, 'routing_eligible': eligible and all(known_execution_environment(row) for row in rows),
            'execution_environment': rows[0]['execution_environment'], 'provider': rows[0]['provider'],
            'model': rows[0]['model'], 'sample_count': len(rows), 'graded_count': len(rows),
            'rate_basis': 'independently_graded_deliveries_only',
            'priced_sample_count': len(costs),
            'cost_status_counts': dict(Counter(row['outcome'].get('cost_status', 'unknown') for row in rows)),
            'success_rate': sum(row['passed'] for row in rows) / len(rows),
            'mean_score': sum(row['score'] for row in rows) / len(rows),
            'mean_duration_ms': sum(durations) / len(durations) if durations else None,
            'timed_sample_count': len(durations), 'unknown_duration_count': len(rows) - len(durations),
            'mean_cost_usd': sum(costs) / len(costs) if len(costs) == len(rows) else None,
            'evidence_missions': sorted({row['mission_id'] for row in rows}),
            'evidence_results': evidence[-16:], 'evidence_result_count': len(evidence),
            'evidence_results_sha256': _sequence_digest(evidence)}


def _sequence_digest(values):
    """Hash internal history without applying the model/binding wire-size limit."""
    hasher = hashlib.sha256(b'[')
    for index, value in enumerate(values):
        if index:
            hasher.update(b',')
        hasher.update(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode())
    hasher.update(b']')
    return hasher.hexdigest()


def routing_performance(row):
    """Bound dispatch receipts while the inspection API retains its mission inventory."""
    missions = row['evidence_missions']
    return {**row, 'mean_duration_ms': None if row.get('unknown_duration_count', 0) else row['mean_duration_ms'],
            'evidence_missions': missions[-16:], 'evidence_mission_count': len(missions),
            'evidence_missions_sha256': _sequence_digest(missions)}
