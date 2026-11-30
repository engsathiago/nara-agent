"""Independently grade observed ordinary workers, preserving uncertain evaluation attempts."""

import base64
from contextlib import closing
import hashlib
import json
import logging
import re
import time

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.learning_runner import ProcessEvaluator
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.outcome_contracts import MAX_ARTIFACT_BYTES, read_contract
from plugins.mission_control.specialist_bindings import bound_execution, canonical, digest
from plugins.mission_control.store import MissionStore, MissionStoreError
from plugins.plugin_storage import plugin_db


logger = logging.getLogger(__name__)
MAX_EVALUATION_REQUEST_BYTES = 4 * 1024 * 1024


def _connection():
    db = plugin_db('mission-control', 'worker-outcomes.db')
    db.execute('PRAGMA busy_timeout=5000')
    db.execute('CREATE TABLE IF NOT EXISTS outcomes (id TEXT PRIMARY KEY, mission_id TEXT NOT NULL, '
               'worker_id TEXT NOT NULL, start_artifact TEXT NOT NULL, stop_artifact TEXT, result_artifact TEXT)')
    db.commit()
    return db


def _put(artifacts, mission_id, value, kind):
    if kind == 'worker-evaluation-request':
        encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False).encode()
        if len(encoded) > MAX_EVALUATION_REQUEST_BYTES:
            raise ValueError('Worker evaluation request exceeds bounded transfer envelope')
    else:
        encoded = canonical(value).encode()
    return artifacts.put_bytes(mission_id, encoded, producer_id='worker-outcome-verifier',
                               media_type='application/json', metadata={'kind': kind}).artifact_id


def _read(artifacts, mission_id, artifact_id):
    return json.loads(artifacts.read_bytes_bounded(mission_id, artifact_id, max_bytes=MAX_ARTIFACT_BYTES))


def _identity(execution, expected):
    if not isinstance(execution, dict) or type(execution.get('version')) is not int or execution['version'] != 1:
        raise ValueError('Unknown worker execution envelope')
    identity = execution['identity']
    if any(identity.get(key) != value for key, value in expected.items()):
        raise ValueError('Worker observation identity mismatch')
    observation = execution['observation_context']
    if not isinstance(observation, dict) or observation.get('version') != 1:
        raise ValueError('Unknown worker observation binding')
    bound, task = bound_execution(observation['binding_token'], identity)
    if not bound.get('evaluation'):
        raise ValueError('Worker has no independent evaluation contract')
    if execution['input'] != {'goal_sha256': digest(task['goal']),
                              'context_sha256': digest(task.get('context') or '')}:
        raise ValueError('Observed worker input differs from frozen dispatch')
    return bound, task


def _route(bound):
    if bound.get('scoped_route'):
        return bound['scoped_route']
    from nara_cli.config import load_config_readonly
    from plugins.mission_control.worker_routing import frozen_ordinary_route
    return frozen_ordinary_route(bound, (load_config_readonly() or {}).get('delegation') or {})


def _tool_surface(value):
    names = value.get('tools')
    return (isinstance(names, list) and bool(names) and len(names) <= 512
            and all(isinstance(name, str) and name for name in names)
            and re.fullmatch(r'[0-9a-f]{64}', str(value.get('tools_schema_sha256', ''))) is not None)


def validate_execution(execution, bound, task):
    from plugins.mission_control.worker_routing import validate_evaluation_config
    validate_evaluation_config(bound)
    if execution.get('execution_environment') != bound.get('execution_environment'):
        raise ValueError('Observed parent execution environment differs from frozen dispatch')
    if bound.get('execution_capabilities') is not None:
        from plugins.mission_control.joint_capabilities import validate_capabilities
        validate_capabilities(bound['execution_capabilities'], bound['execution_environment'])
        if execution.get('execution_capabilities') != bound['execution_capabilities']:
            raise ValueError('Observed host capabilities differ from frozen dispatch')
    from plugins.mission_control.worker_comparisons import observed_pair
    observed_pair(execution, bound)
    route = _route(bound)
    if route.get('scoped_execution', {}).get('version') == 2:
        from plugins.mission_control.worker_deliveries import evaluation_artifacts
        spec = route['scoped_execution']
        expected = {'version': 1, 'input_manifest_sha256': spec['workspace']['input_manifest_sha256'],
                    'output_contract_sha256': digest(canonical(spec['workspace']['output_contract'])), 'budgets': spec['budgets']}
        if execution['runtime'].get('workspace_execution') != expected:
            raise ValueError('Observed workspace contract or budget differs from frozen execution')
        evaluation_artifacts(ArtifactStore.open_default(), bound['evaluation']['mission_id'], execution)
    trace = execution['route']
    attempts = trace.get('attempts')
    if trace.get('provenance') != 'observed_attempts' or trace.get('truncated') or not attempts:
        raise ValueError('Worker model provenance is incomplete')
    endpoint = route.get('base_url')
    if not endpoint:
        raise ValueError('Worker endpoint is not explicit in the frozen route')
    for attempt in attempts:
        if (attempt.get('status') != 'response' or attempt.get('model') != route['model']
                or attempt.get('provider') != route['provider']
                or attempt.get('endpoint_sha256') != digest(endpoint)
                or attempt.get('response_model') != route['model']
                or attempt.get('served_model') not in (None, '', route['model'])
                or not _tool_surface(attempt)):
            raise ValueError('Observed model attempt differs from frozen route or lacks provider evidence')
    runtime = execution['runtime']
    if not _tool_surface(runtime) or runtime.get('tools_basis') in (None, '', 'unknown'):
        raise ValueError('Actual worker tool configuration is unknown')
    expected_profile = route.get('worker_profile')
    if expected_profile is not None and runtime.get('worker_profile') != expected_profile:
        raise ValueError('Actual worker profile differs from frozen route')
    _required_tool_evidence(execution, bound, task, route)
    outcome = execution['outcome']
    summary = outcome.get('summary')
    if (outcome.get('status') != 'completed' or outcome.get('summary_truncated')
            or outcome.get('summary_redacted') or not isinstance(summary, str)
            or digest(summary) != outcome.get('summary_sha256')
            or len(summary.encode()) != outcome.get('summary_bytes')):
        raise ValueError('Worker delivery is incomplete, transformed, or has invalid integrity')
    return route


def _task_artifacts(artifacts, mission, worker_id):
    result, total = [], 0
    for item in mission.artifacts.values():
        if item.get('producer_id') != worker_id or item.get('metadata', {}).get('task_id') != worker_id:
            continue
        content = artifacts.read_bytes_bounded(mission.mission_id, item['artifact_id'], max_bytes=MAX_ARTIFACT_BYTES)
        total += len(content)
        if total > MAX_ARTIFACT_BYTES or len(result) >= 20:
            raise ValueError('Worker artifact evidence exceeds evaluator bounds')
        result.append({'artifact_id': item['artifact_id'], 'sha256': item['sha256'],
                       'media_type': item['media_type'], 'content_base64': base64.b64encode(content).decode()})
    return result


def _evaluate(bound, task, execution):
    evaluation = bound['evaluation']
    artifacts, _, oracle = read_contract(evaluation)
    rubric, mission_id = evaluation['rubric'], evaluation['mission_id']
    mission = artifacts.missions.get(mission_id)
    if _route(bound).get('scoped_execution', {}).get('version') == 2:
        from plugins.mission_control.worker_deliveries import evaluation_artifacts
        produced = evaluation_artifacts(artifacts, mission_id, execution)
    else:
        produced = _task_artifacts(artifacts, mission, execution['identity']['worker_id'])
    case = {'task': {'goal': task['goal'], 'context': task.get('context') or '',
                     'category': task.get('task_category')}, 'outcome': execution['outcome'],
            'execution': execution, 'oracle': oracle,
            'artifacts': produced}
    request_id = _put(artifacts, mission_id, {'schema_version': 1, 'case': case, 'candidate': None},
                      'worker-evaluation-request')
    evaluator = artifacts.get(mission_id, rubric['evaluator_artifact_id'])
    runner = ProcessEvaluator(evaluator.location, artifacts.root, timeout=rubric['timeout_seconds'], python_script=True)
    started = time.monotonic()
    result = runner(None, case)
    elapsed = round((time.monotonic() - started) * 1000)
    evidence = []
    for item in result['evidence']:
        artifact = artifacts.put_file(mission_id, item['path'], producer_id='worker-outcome-verifier',
                                      metadata={'kind': 'worker-evaluator-evidence'})
        if artifact.sha256 != item['sha256'] or artifact.size_bytes != item['bytes']:
            raise ValueError('Independent evaluator evidence changed')
        evidence.append(artifact.artifact_id)
    raw_id = _put(artifacts, mission_id, {'request_artifact_id': request_id, 'evaluator_sha256': runner.sha256,
                                         'response': result}, 'worker-evaluator-response')
    return {'evaluator_result_artifact_id': raw_id, 'score': result['score'], 'passed': result['score'] >= rubric['pass_score'],
            'feedback': result.get('feedback'), 'request_artifact_id': request_id,
            'evidence_artifact_ids': evidence, 'evaluator_duration_ms': elapsed,
            'evaluator_cost_usd': result.get('cost_usd')}


def _finish(row, execution, bound, task):
    artifacts = ArtifactStore.open_default()
    mission_id, identity = bound['evaluation']['mission_id'], execution['identity']
    result = {'version': 1, 'execution_id': row, 'evaluation': bound['evaluation'],
              'configuration_key': bound['configuration_key'], 'identity': identity,
              'status': 'indeterminate', 'execution_artifact_id': None}
    stop_id = _put(artifacts, mission_id, execution, 'worker-execution-stop')
    with closing(_connection()) as db, db:
        claimed = db.execute('UPDATE outcomes SET stop_artifact=? WHERE id=? AND stop_artifact IS NULL',
                             (stop_id, row)).rowcount
    if not claimed:
        _recover(row, stop_id)
        return  # An admitted attempt, even interrupted, is never automatically regraded.
    with closing(_connection()) as db:
        result['start_artifact_id'] = db.execute('SELECT start_artifact FROM outcomes WHERE id=?', (row,)).fetchone()[0]
    ledger = ExperienceLedger.open_default()
    ledger.record(kind='worker.outcome.pending', event_id='worker-outcome-intent:' + row,
                  mission_id=mission_id, task_id=identity['worker_id'], status='indeterminate',
                  payload={'execution_artifact_id': stop_id, 'category': task.get('task_category'), 'reason': 'Evaluation admitted; completion unconfirmed'})
    result['execution_artifact_id'] = stop_id
    try:
        route = validate_execution(execution, bound, task)
        result.update(_evaluate(bound, task, execution), status='graded',
                      provider=route['provider'], model=route['model'])
    except (ValueError, KeyError, TypeError, OSError, MissionStoreError) as exc:
        result['reason'] = str(exc)[:1000]
        if getattr(exc, 'evidence', None):
            artifact = artifacts.put_file(mission_id, exc.evidence['path'], producer_id='worker-outcome-verifier',
                                          metadata={'kind': 'worker-evaluator-failure'})
            result['failure_artifact_id'] = artifact.artifact_id
    result_id = _put(artifacts, mission_id, result, 'worker-outcome-result')
    with closing(_connection()) as db, db:
        db.execute('UPDATE outcomes SET result_artifact=? WHERE id=? AND result_artifact IS NULL', (result_id, row))
    _publish(result_id, result, task.get('task_category'))
    from plugins.mission_control.worker_comparisons import publish_comparison
    publish_comparison(execution, artifacts)


def _publish(result_id, result, category):
    identity, row = result['identity'], result['execution_id']
    ExperienceLedger.open_default().record(kind='worker.outcome.' + result['status'], event_id='worker-outcome:' + row,
                  mission_id=result['evaluation']['mission_id'], task_id=identity['worker_id'], session_id=identity['parent_session_id'],
                  model=result.get('model'), provider=result.get('provider'), status=result['status'],
                  payload={'result_artifact_id': result_id, 'category': category})


def observe_worker_outcome(*, phase, parent_session_id, worker_id, child_session_id=None, execution=None, **_):
    if phase not in ('start', 'stop') or not execution or not execution.get('observation_context'):
        return
    expected = {'parent_session_id': parent_session_id, 'worker_id': worker_id, 'child_session_id': child_session_id}
    bound, task = _identity(execution, expected)
    identity, mission_id = execution['identity'], bound['evaluation']['mission_id']
    mission = MissionStore.open_default().mission_for_task(worker_id)
    if mission is None or mission.mission_id != mission_id:
        raise ValueError('Observed worker is not bound to the evaluation mission')
    row = digest(canonical(identity))
    artifacts = ArtifactStore.open_default()
    if phase == 'start':
        if execution.get('execution_environment') != bound.get('execution_environment'):
            raise ValueError('Worker admission environment differs from frozen dispatch')
        start = _put(artifacts, mission_id, execution, 'worker-execution-start')
        with closing(_connection()) as db, db:
            db.execute('INSERT OR IGNORE INTO outcomes VALUES (?,?,?,?,NULL,NULL)', (row, mission_id, worker_id, start))
            from plugins.mission_control.worker_comparisons import record_start
            record_start(db, row, execution, bound)
        return
    with closing(_connection()) as db:
        existing = db.execute('SELECT start_artifact,stop_artifact FROM outcomes WHERE id=?', (row,)).fetchone()
    if existing is None:
        raise ValueError('Worker completion has no durable observed start')
    start = _read(artifacts, mission_id, existing[0])
    if any(start.get(key) != execution.get(key) for key in ('identity', 'input', 'observation_context', 'execution_environment', 'execution_capabilities', 'execution_pair')):
        raise ValueError('Worker completion differs from its observed start')
    _finish(row, execution, bound, task)


def _recover(row, stop_id):
    with closing(_connection()) as db:
        stored = db.execute('SELECT mission_id,stop_artifact,result_artifact FROM outcomes WHERE id=?', (row,)).fetchone()
    if stored[1] != stop_id:
        raise ValueError('Repeated worker completion differs from admitted evaluation')
    if stored[2]:
        artifacts = ArtifactStore.open_default()
        result = _read(artifacts, stored[0], stored[2])
        _publish(stored[2], result, result['evaluation']['rubric']['category'])
        from plugins.mission_control.worker_comparisons import publish_comparison
        publish_comparison(_read(artifacts, stored[0], stored[1]), artifacts)


def observe_outcome_safely(**kwargs):
    try:
        observe_worker_outcome(**kwargs)
    except (ValueError, KeyError, TypeError, OSError, MissionStoreError) as exc:
        worker_id = kwargs.get('worker_id')
        mission = MissionStore.open_default().mission_for_task(worker_id) if worker_id else None
        if mission is None:
            logger.warning('Ordinary outcome unavailable: %s', exc)
            return
        key = digest(canonical([kwargs.get('phase'), worker_id, str(exc)]))
        ExperienceLedger.open_default().record(kind='worker.outcome.rejected', event_id='worker-outcome-rejected:' + key,
            mission_id=mission.mission_id, task_id=worker_id, status='indeterminate',
            payload={'reason': str(exc)[:1000]})


def _required_tool_evidence(execution, bound, task, route):
    from plugins.mission_control.joint_capabilities import required_tools
    needed = required_tools(task)
    if not needed:
        return
    observed = {name for attempt in execution['route']['attempts'] for name in attempt.get('tools', [])}
    surface = execution['runtime'].get('callable_surface')
    # Legacy receipts without an actual child snapshot can prove directly exposed
    # tools only. Joint allocation additionally requires the admitted child catalog.
    if bound.get('joint_decision'):
        if (not isinstance(surface, dict) or surface.get('status') != 'known' or not _tool_surface(surface)
                or not needed <= set(surface['tools'])):
            raise ValueError('Required tools are absent from the actual child callable surface')
    if needed <= observed:
        return
    if surface and surface.get('status') == 'known' and _tool_surface(surface) and (
            needed <= set(surface['tools']) and 'tool_call' in observed):
        return  # The real child bridge exposes these deferred tools; this is not a tool-use claim.
    raise ValueError('Required tools were not available on the observed worker surface')
