"""Operator-pinned ordinary-task rubrics; private inputs never enter child prompts."""

import hashlib
import json
import math
import sys
from pathlib import Path

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.delegate_workers import _owner
from plugins.mission_control.model_benchmark_schema import execution_fingerprint
from plugins.mission_control.specialist_bindings import canonical, digest
from plugins.mission_control.store import MissionStore


MAX_ARTIFACT_BYTES = 1_000_000


def _read_file(path):
    with Path(path).expanduser().open('rb') as source:
        content = source.read(MAX_ARTIFACT_BYTES + 1)
    if not content or len(content) > MAX_ARTIFACT_BYTES:
        raise ValueError('Outcome evaluator/oracle must contain 1-1000000 bytes')
    return content


def configured_evaluator(task, config):
    settings = ((config.get('backends') or {}).get('nara-measured') or {})
    entries = settings.get('outcome_evaluators') or {}
    if not isinstance(entries, dict):
        raise ValueError('outcome_evaluators must be a category mapping')
    return entries.get(task.get('task_category'))


def freeze_evaluation(task, config, session_id):
    settings = configured_evaluator(task, config)
    if settings is None:
        return None
    allowed = {'version', 'evaluator_path', 'sha256', 'criterion', 'pass_score', 'timeout_seconds', 'oracle_path'}
    required = allowed - {'oracle_path'}
    if (not isinstance(settings, dict) or set(settings) - allowed or not required <= set(settings)
            or type(settings.get('version')) is not int or settings['version'] != 1):
        raise ValueError('Invalid outcome evaluator configuration')
    criterion, score, timeout = settings['criterion'], settings['pass_score'], settings['timeout_seconds']
    if not isinstance(criterion, str) or not criterion.strip() or len(criterion) > 1000:
        raise ValueError('Outcome criterion must contain 1-1000 characters')
    if (type(score) not in (int, float) or not math.isfinite(score) or not 0 < score <= 1
            or type(timeout) not in (int, float) or not math.isfinite(timeout) or not 1 <= timeout <= 120):
        raise ValueError('Outcome pass_score must be positive <=1 and timeout_seconds between 1 and 120')
    if Path(settings['evaluator_path']).suffix != '.py':
        raise ValueError('Outcome evaluator must be a pinned Python script')
    source = _read_file(settings['evaluator_path'])
    if hashlib.sha256(source).hexdigest() != settings['sha256']:
        raise ValueError('Outcome evaluator source hash changed')
    oracle = _read_file(settings['oracle_path']) if settings.get('oracle_path') else b'null'
    json.loads(oracle)
    missions = MissionStore.open_default()
    mission = _owner(missions, session_id, None)
    if mission is None:
        return None  # No invented mission or fabricated task verification.
    artifacts = ArtifactStore.open_default()
    rubric = {'version': 1, 'category': task['task_category'], 'criterion': criterion,
              'pass_score': float(score), 'timeout_seconds': float(timeout),
              'evaluator_sha256': settings['sha256'], 'oracle_sha256': hashlib.sha256(oracle).hexdigest()}
    for kind, content in (('evaluator', source), ('oracle', oracle)):
        artifact = artifacts.put_bytes(mission.mission_id, content, producer_id='worker-outcome-contract',
                                       metadata={'kind': 'worker-outcome-' + kind})
        rubric[kind + '_artifact_id'] = artifact.artifact_id
    return {'mission_id': mission.mission_id, 'rubric': rubric,
            'rubric_hash': digest(canonical(rubric)), 'config_hash': execution_fingerprint(), 'runtime_hash': runtime_fingerprint()}


def read_contract(evaluation):
    artifacts = ArtifactStore.open_default()
    rubric = evaluation['rubric']
    if digest(canonical(rubric)) != evaluation['rubric_hash']:
        raise ValueError('Outcome rubric hash mismatch')
    mission_id = evaluation['mission_id']
    source = artifacts.read_bytes_bounded(mission_id, rubric['evaluator_artifact_id'], max_bytes=MAX_ARTIFACT_BYTES)
    oracle = artifacts.read_bytes_bounded(mission_id, rubric['oracle_artifact_id'], max_bytes=MAX_ARTIFACT_BYTES)
    if (hashlib.sha256(source).hexdigest() != rubric['evaluator_sha256']
            or hashlib.sha256(oracle).hexdigest() != rubric['oracle_sha256']):
        raise ValueError('Outcome evaluator or oracle changed')
    return artifacts, source, json.loads(oracle)


def configuration_key(bound, route):
    """Case input stays separate from the configuration whose outcomes can inform routing."""
    evaluation = bound['evaluation']
    clean_route = {key: value for key, value in route.items()
                   if key not in {'api_key', 'label', 'observation_context'}}
    if 'scoped_execution' in clean_route:
        clean_route['scoped_execution'] = {key: value for key, value in clean_route['scoped_execution'].items()
                                           if key != 'memory_ids'}
    return digest(canonical({'version': 1, 'rubric_hash': evaluation['rubric_hash'],
        'config_hash': evaluation['config_hash'], 'runtime_hash': evaluation['runtime_hash'],
        'dispatch_settings': bound.get('dispatch_settings', {}),
        'specialist': {key: bound['selected'][key] for key in ('source', 'specialist_id', 'prompt_hash')}
                       if bound.get('selected') else None, 'route': clean_route}))


def runtime_fingerprint():
    """Hash installed Python behavior, not checkout paths or unrelated documentation."""
    from nara_cli._startup_fast import project_root_str
    root = Path(project_root_str())
    paths = list(root.glob('*.py'))
    for directory in ('agent', 'tools', 'nara_cli', 'plugins/mission_control'):
        paths.extend((root / directory).rglob('*.py'))
    paths.extend(path for path in (root / 'uv.lock', root / 'pyproject.toml') if path.is_file())
    hasher = hashlib.sha256(sys.version.encode())
    for path in sorted(set(paths)):
        hasher.update(str(path.relative_to(root)).encode() + b'\0')
        hasher.update(hashlib.sha256(path.read_bytes()).digest())
    return hasher.hexdigest()
