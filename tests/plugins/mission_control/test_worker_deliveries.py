"""Sealed files survive handoff and retries without confusing blob identity with authorship."""

import base64
import argparse
import copy
import hashlib
import json
from pathlib import Path
import uuid

import pytest

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.delegate_workers import _observe_delegate_worker
from plugins.mission_control.specialist_bindings import canonical, digest, freeze_call
from plugins.mission_control.store import IdempotencyConflictError, MissionStore, MissionStoreError, reconstruct_events
from plugins.mission_control.store_deliveries import revoke_delivery
from plugins.mission_control.worker_deliveries import (
    commit_workspace_delivery, evaluation_artifacts, freeze_workspace, import_workspace_delivery, prepare_workspace,
)


CONTRACT = {'version': 1, 'required_paths': ['source.py'], 'allow_extra_files': False,
            'max_files': 2, 'max_total_bytes': 65536, 'max_file_bytes': 65536}


@pytest.fixture
def mission(tmp_path, monkeypatch):
    home = tmp_path / 'profile'
    home.mkdir()
    monkeypatch.setenv('NARA_HOME', str(home))
    (home / 'config.yaml').write_text('{}')
    store = MissionStore.open_default()
    store.create(Mission(mission_id='work', objective='Deliver executable files',
                         completion_criteria=['independent execution passes'], goal_ref={'session_id': 'parent'}))
    return store


def request(call, *, inputs=None, mission_id='work', parent='parent'):
    """Freeze through the real binding store and admit through the native lifecycle observer."""
    token = uuid.uuid4().hex + uuid.uuid4().hex[:16]
    actor = {'parent_session_id': parent, 'tool_call_id': call, 'task_index': 0, 'worker_id': 'worker-' + call}
    workspace = freeze_workspace(mission_id, inputs or [], CONTRACT)
    execution = {'version': 2, 'backend': 'ollama-local-workspace', 'memory_ids': [],
                 'terminal': {'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/docker.sock'},
                 'workspace': workspace, 'budgets': {'max_output_tokens': 1024, 'run_seconds': 60}}
    task = {'goal': 'Write the requested Python source', 'execution': 'scoped_workspace', 'delegation_binding': token}
    bound = {'binding_token': token, 'selected': None, 'instructions': '', 'scoped_route': {
        'scoped_execution': execution, 'worker_profile': {'version': 1, 'toolsets': ['file'], 'max_iterations': 4}}}
    freeze_call({'tasks': [task]}, parent, call, lambda: {'args': {'tasks': [task]}, 'specialists': [bound]})
    _observe_delegate_worker(phase='start', parent_session_id=parent, child_session_id=None,
        worker_id=actor['worker_id'], worker_kind='scoped_workspace')
    return {'version': 1, 'identity': actor, 'observation_context': {'version': 1, 'binding_token': token},
            'execution': execution, 'plan_sha256': digest(call)}


def bundle(req, *, content=b'print(42)\n', status='completed', files=True):
    row = {'path': 'source.py', 'sha256': hashlib.sha256(content).hexdigest(), 'size_bytes': len(content),
           'content_base64': base64.b64encode(content).decode()}
    return {**req, 'manifest': {'version': 1, 'status': status,
        'input_manifest_sha256': req['execution']['workspace']['input_manifest_sha256'],
        'output_contract_sha256': digest(canonical(CONTRACT)), 'files': [row] if files else []}}


def selector(receipt):
    return {'delivery_id': receipt['delivery_id'], 'source_path': 'source.py', 'path': 'module.py'}


def test_complete_files_handoff_evaluator_authority_and_replay(mission):
    producer = request('producer')
    receipt = commit_workspace_delivery(bundle(producer), {})
    consumer = request('consumer', inputs=[selector(receipt)])
    prepared = prepare_workspace(consumer, {})
    assert base64.b64decode(prepared['files'][0]['content_base64']) == b'print(42)\n'
    assert prepared['files'][0]['path'] == 'module.py'
    events = mission.events('work')
    assert commit_workspace_delivery(bundle(producer), {}) == receipt
    assert mission.events('work') == events
    restarted = MissionStore(mission.path)
    assert reconstruct_events(restarted.events('work')) == restarted.get('work')
    artifacts = evaluation_artifacts(ArtifactStore.open_default(), 'work',
        {'identity': producer['identity'], 'workspace_delivery': receipt})
    assert artifacts[0]['path'] == 'source.py'
    with pytest.raises(ValueError, match='another execution'):
        evaluation_artifacts(ArtifactStore.open_default(), 'work', {'identity': consumer['identity'], 'workspace_delivery': receipt})


def test_identical_blobs_keep_distinct_producer_manifests(mission):
    first = commit_workspace_delivery(bundle(request('one')), {})
    second = commit_workspace_delivery(bundle(request('two')), {})
    assert first['files'] == second['files']
    assert first['delivery_id'] != second['delivery_id']
    assert first['manifest_artifact_id'] != second['manifest_artifact_id']
    assert len(mission.get('work').worker_deliveries) == 2
    blobs = [row for row in mission.get('work').artifacts.values() if row['metadata'].get('kind') == 'workspace-blob']
    assert len(blobs) == 1


def test_revoked_input_denies_prepare_replay_and_evaluation(mission):
    source = request('source')
    receipt = commit_workspace_delivery(bundle(source), {})
    consumer = request('consumer', inputs=[selector(receipt)])
    assert prepare_workspace(consumer, {})['files']
    revoke_delivery(mission, 'work', receipt['delivery_id'])
    with pytest.raises(ValueError, match='unavailable'):
        prepare_workspace(consumer, {})
    with pytest.raises(ValueError, match='unavailable'):
        commit_workspace_delivery(bundle(source), {})
    with pytest.raises(ValueError, match='unavailable'):
        evaluation_artifacts(ArtifactStore.open_default(), 'work', {'identity': source['identity'], 'workspace_delivery': receipt})


def test_other_mission_cannot_import_an_existing_delivery(mission):
    receipt = commit_workspace_delivery(bundle(request('source')), {})
    mission.create(Mission(mission_id='other', objective='Separate task', completion_criteria=['done'], goal_ref={'session_id': 'other'}))
    with pytest.raises(ValueError, match='unavailable'):
        request('other', parent='other', mission_id='other', inputs=[selector(receipt)])


def test_operator_cli_import_grants_a_snapshot_to_another_mission(mission, capsys):
    from plugins.mission_control.cli import register_cli
    source = commit_workspace_delivery(bundle(request('source')), {})
    mission.create(Mission(mission_id='target', objective='Use the reviewed source',
                           completion_criteria=['independent test passes'], goal_ref={'session_id': 'target'}))
    parser = argparse.ArgumentParser()
    register_cli(parser)
    args = parser.parse_args(['delivery-import', 'work', source['delivery_id'], 'target', '--actor', 'operator'])
    assert args.func(args) == 0
    imported = json.loads(capsys.readouterr().out)
    assert imported['source_delivery']['mission_id'] == 'work'
    assert imported['source_delivery']['delivery_id'] == source['delivery_id']
    assert imported['delivery_id'] != source['delivery_id']
    assert args.func(args) == 0
    assert json.loads(capsys.readouterr().out) == imported
    assert len([event for event in mission.events('target') if event.event_type == 'mission.worker_delivery_imported']) == 1
    consumer = request('consumer', mission_id='target', parent='target', inputs=[selector(imported)])
    assert base64.b64decode(prepare_workspace(consumer, {})['files'][0]['content_base64']) == b'print(42)\n'
    assert mission.verify_projection('target')
    revoke_delivery(mission, 'work', source['delivery_id'])
    assert args.func(args) == 0
    assert json.loads(capsys.readouterr().out) == imported
    assert prepare_workspace(consumer, {})['files']  # The explicit import is an independent snapshot.
    revoke_delivery(mission, 'target', imported['delivery_id'])
    with pytest.raises(ValueError, match='unavailable'):
        prepare_workspace(consumer, {})


def test_cross_mission_import_rechecks_revocation_after_blob_copy(mission, monkeypatch):
    import plugins.mission_control.worker_deliveries as deliveries
    source = commit_workspace_delivery(bundle(request('source')), {})
    mission.create(Mission(mission_id='target', objective='Separate task',
                           completion_criteria=['done'], goal_ref={'session_id': 'target'}))
    original = deliveries._put_blob

    def revoke_before_commit(artifacts, mission_id, content):
        result = original(artifacts, mission_id, content)
        revoke_delivery(mission, 'work', source['delivery_id'])
        return result

    monkeypatch.setattr(deliveries, '_put_blob', revoke_before_commit)
    with pytest.raises(MissionStoreError, match='no longer authorized'):
        import_workspace_delivery(ArtifactStore.open_default(), 'work', source['delivery_id'], 'target')
    assert not mission.get('target').worker_deliveries
    assert not any(event.event_type == 'mission.worker_delivery_imported' for event in mission.events('target'))


def test_cross_mission_import_refuses_a_terminal_target(mission):
    source = commit_workspace_delivery(bundle(request('source')), {})
    mission.create(Mission(mission_id='target', objective='Closed work', completion_criteria=['done']))
    mission.transition('target', 'cancelled')
    with pytest.raises(MissionStoreError, match='valid target'):
        import_workspace_delivery(ArtifactStore.open_default(), 'work', source['delivery_id'], 'target')
    assert not mission.get('target').worker_deliveries


def test_input_file_directory_collision_is_rejected_before_transfer(mission):
    receipt = commit_workspace_delivery(bundle(request('source')), {})
    with pytest.raises(ValueError, match='overlap'):
        request('consumer', inputs=[{**selector(receipt), 'path': 'package'}, {**selector(receipt), 'path': 'package/module.py'}])


def test_corrupt_blob_denies_handoff_and_grading(mission):
    req = request('source')
    receipt = commit_workspace_delivery(bundle(req), {})
    artifact = ArtifactStore.open_default().get('work', receipt['files'][0]['artifact_id'])
    Path(artifact.location).write_bytes(b'poisoned')
    with pytest.raises(MissionStoreError, match='verification failed'):
        request('consumer', inputs=[selector(receipt)])
    with pytest.raises(MissionStoreError, match='verification failed'):
        evaluation_artifacts(ArtifactStore.open_default(), 'work', {'identity': req['identity'], 'workspace_delivery': receipt})


def test_partial_manifest_is_preserved_but_not_consumable_or_gradeable(mission):
    req = request('partial')
    receipt = commit_workspace_delivery(bundle(req, status='partial', files=False), {})
    assert receipt['status'] == 'partial'
    with pytest.raises(ValueError, match='not complete'):
        request('consumer', inputs=[selector(receipt)])
    with pytest.raises(ValueError, match='not complete'):
        evaluation_artifacts(ArtifactStore.open_default(), 'work', {'identity': req['identity'], 'workspace_delivery': receipt})


@pytest.mark.parametrize('change', ['path', 'hash', 'size', 'required', 'identity', 'plan'])
def test_changed_or_invalid_bundle_never_replaces_delivery(mission, change):
    req = request('source')
    original = bundle(req)
    receipt = commit_workspace_delivery(original, {})
    changed = copy.deepcopy(original)
    targets = {'path': (changed['manifest']['files'][0], 'path', '../escape.py'),
               'hash': (changed['manifest']['files'][0], 'sha256', '0' * 64),
               'size': (changed['manifest']['files'][0], 'size_bytes', 65537),
               'required': (changed['manifest'], 'files', []),
               'identity': (changed['identity'], 'worker_id', 'unadmitted-worker'),
               'plan': (changed, 'plan_sha256', 'b' * 64)}
    target, key, value = targets[change]
    target[key] = value
    with pytest.raises((ValueError, IdempotencyConflictError)):
        commit_workspace_delivery(changed, {})
    assert mission.get('work').worker_deliveries[receipt['delivery_id']]['manifest_artifact_id'] == receipt['manifest_artifact_id']


def test_crash_after_artifact_persistence_recovers_commit_without_reexecution(mission, monkeypatch):
    import plugins.mission_control.worker_deliveries as deliveries
    req = bundle(request('crash'))
    original = deliveries.commit_delivery
    def crash(*_):
        raise OSError('simulated owner reset after blobs and manifest were stored')
    monkeypatch.setattr(deliveries, 'commit_delivery', crash)
    with pytest.raises(OSError, match='owner reset'):
        commit_workspace_delivery(req, {})
    assert not mission.get('work').worker_deliveries
    assert mission.get('work').artifacts
    monkeypatch.setattr(deliveries, 'commit_delivery', original)
    receipt = commit_workspace_delivery(req, {})
    assert receipt['status'] == 'completed'
    assert commit_workspace_delivery(req, {}) == receipt


def test_concurrent_delivery_commits_have_one_authoritative_receipt(mission):
    from concurrent.futures import ThreadPoolExecutor
    from contextvars import copy_context
    req = bundle(request('concurrent'))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(copy_context().run, commit_workspace_delivery, req, {}) for _ in range(2)]
        receipts = [future.result(timeout=10) for future in futures]
    assert receipts[0] == receipts[1]
    assert len([event for event in mission.events('work') if event.event_type == 'mission.worker_delivery_committed']) == 1


def test_input_revoked_during_export_cannot_be_committed(mission, monkeypatch):
    import plugins.mission_control.worker_deliveries as deliveries
    source = commit_workspace_delivery(bundle(request('source')), {})
    req = bundle(request('consumer', inputs=[selector(source)]))
    original = deliveries.commit_delivery
    def revoked_before_commit(store, mission_id, receipt):
        revoke_delivery(store, mission_id, source['delivery_id'])
        return original(store, mission_id, receipt)
    monkeypatch.setattr(deliveries, 'commit_delivery', revoked_before_commit)
    with pytest.raises(MissionStoreError, match='no longer authorized'):
        commit_workspace_delivery(req, {})
    assert len(mission.get('work').worker_deliveries) == 1


def test_process_evaluator_receives_executable_bytes_not_a_worker_host_path(mission, tmp_path):
    from plugins.mission_control.learning_runner import ProcessEvaluator
    req = request('executable')
    receipt = commit_workspace_delivery(bundle(req), {})
    grader = tmp_path / 'grader.py'
    grader.write_text('''import base64,json,pathlib,subprocess,sys
case=json.load(sys.stdin)['case']
source=base64.b64decode(case['artifacts'][0]['content_base64'])
pathlib.Path('subject.py').write_bytes(source)
observed=subprocess.check_output([sys.executable,'subject.py'],timeout=3).decode().strip()
pathlib.Path('proof.json').write_text(json.dumps({'observed':observed}))
print(json.dumps({'score':float(observed=='42'),'artifact_paths':['proof.json']}))
''')
    actual = evaluation_artifacts(ArtifactStore.open_default(), 'work', {'identity': req['identity'], 'workspace_delivery': receipt})
    result = ProcessEvaluator(grader, tmp_path / 'evaluation', python_script=True, timeout=5)(None, {'artifacts': actual})
    assert result['score'] == 1
    assert json.loads(Path(result['evidence'][0]['path']).read_text()) == {'observed': '42'}
