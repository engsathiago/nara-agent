"""Synchronous scoped-workspace delivery callbacks backed by canonical mission artifacts."""

import base64
import hashlib
import json

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.delivery_contracts import MAX_BYTES, decode_outputs, identity, output_contract, selectors, sha
from plugins.mission_control.specialist_bindings import bound_execution, canonical, digest
from plugins.mission_control.store import MissionStoreError
from plugins.mission_control.store_deliveries import commit_delivery


def _read_manifest(artifacts, mission_id, delivery_id, *, complete=True):
    mission = artifacts.missions.get(mission_id)
    row = mission.worker_deliveries.get(sha(delivery_id)) if mission else None
    if row is None or row.get('revoked') or complete and row['status'] != 'completed':
        raise ValueError('Worker delivery is unavailable or not complete')
    raw = artifacts.read_bytes_bounded(mission_id, row['manifest_artifact_id'], max_bytes=MAX_BYTES)
    if hashlib.sha256(raw).hexdigest() != row['manifest_sha256']:
        raise ValueError('Worker delivery manifest failed verification')
    manifest = json.loads(raw)
    expected = {'version': 1, 'delivery_id': delivery_id, 'manifest_artifact_id': row['manifest_artifact_id'],
                'manifest_sha256': row['manifest_sha256'], 'identity': manifest['identity'],
                'status': manifest['status'], 'files': manifest['files'],
                'input_delivery_ids': sorted({item['delivery_id'] for item in manifest['input_manifest']['files']})}
    if 'source_delivery' in manifest:
        expected['source_delivery'] = manifest['source_delivery']
    if {key: value for key, value in row.items() if key != 'revoked'} != expected:
        raise ValueError('Worker delivery receipt does not match its sealed manifest')
    return manifest, expected


def resolve_inputs(artifacts, mission_id, inputs):
    """Resolve selectors only within their authorized mission and committed producer manifest."""
    metadata, transferred, total = [], [], 0
    for selector in selectors(inputs):
        manifest, _ = _read_manifest(artifacts, mission_id, selector['delivery_id'])
        matches = [row for row in manifest['files'] if row['path'] == selector['source_path']]
        if len(matches) != 1:
            raise ValueError('Workspace input is absent from its producer delivery')
        source = matches[0]
        content = artifacts.read_bytes_bounded(mission_id, source['artifact_id'], max_bytes=MAX_BYTES)
        total += len(content)
        if (total > MAX_BYTES or len(content) != source['size_bytes']
                or hashlib.sha256(content).hexdigest() != source['sha256']):
            raise ValueError('Workspace input failed content verification')
        row = {**selector, **{key: source[key] for key in ('artifact_id', 'sha256', 'size_bytes')}}
        metadata.append(row)
        transferred.append({**row, 'content_base64': base64.b64encode(content).decode('ascii')})
    manifest = {'version': 1, 'files': metadata}
    return manifest, transferred


def freeze_workspace(mission_id, inputs, contract):
    """Called inside dispatch preparation: freeze authorized input hashes without exposing bytes."""
    inputs = selectors(inputs)
    manifest, _ = resolve_inputs(ArtifactStore.open_default(), mission_id, inputs)
    return {'version': 1, 'inputs': inputs, 'input_manifest_sha256': digest(canonical(manifest)),
            'output_contract': output_contract(contract)}


def _authorize(request):
    if not isinstance(request, dict) or type(request.get('version')) is not int or request['version'] != 1:
        raise ValueError('Unknown workspace callback request')
    actor = identity(request['identity'])
    sha(request['plan_sha256'])
    observation = request['observation_context']
    if not isinstance(observation, dict) or observation.get('version') != 1:
        raise ValueError('Workspace callback has no frozen binding')
    bound, _ = bound_execution(observation['binding_token'], actor)
    expected = bound.get('scoped_route', {}).get('scoped_execution')
    if (not isinstance(expected, dict) or expected.get('version') != 2
            or expected.get('backend') not in {'ollama-local-workspace', 'ollama-cloud-workspace'}
            or request['execution'] != expected):
        raise ValueError('Workspace execution changed after dispatch preparation')
    artifacts = ArtifactStore.open_default()
    mission = artifacts.missions.mission_for_task(actor['worker_id'])
    spec = mission.task_requests.get(actor['worker_id'], {}).get('spec', {}) if mission else {}
    if mission is None or spec.get('parent_session_id') != actor['parent_session_id']:
        raise ValueError('Workspace worker has no canonical mission lease')
    if bound.get('evaluation') and bound['evaluation']['mission_id'] != mission.mission_id:
        raise ValueError('Workspace evaluation belongs to another mission')
    workspace = expected['workspace']
    contract = output_contract(workspace['output_contract'])
    if contract != workspace['output_contract']:
        raise ValueError('Workspace output contract is not canonical')
    prepared, files = resolve_inputs(artifacts, mission.mission_id, workspace['inputs'])
    if digest(canonical(prepared)) != workspace['input_manifest_sha256']:
        raise ValueError('Workspace inputs changed after preparation')
    return artifacts, mission, actor, prepared, files, contract


def prepare_workspace(request, config):
    """Return bounded bytes only for the host-observed execution's immutable input selectors."""
    _, _, _, prepared, files, contract = _authorize(request)
    return {'version': 1, 'input_manifest': prepared, 'input_manifest_sha256': digest(canonical(prepared)),
            'files': files, 'output_contract': contract}


def _put_blob(artifacts, mission_id, content):
    key = 'sha256:' + hashlib.sha256(content).hexdigest()
    existing = artifacts.get(mission_id, key)
    if existing is not None:
        if artifacts.read_bytes_bounded(mission_id, key, max_bytes=MAX_BYTES) != content:
            raise MissionStoreError('Workspace artifact content changed')
        return key
    # Blob metadata describes storage, never authorship; producer authority is the unique manifest.
    return artifacts.put_bytes(mission_id, content, producer_id='workspace-content-store',
        metadata={'kind': 'workspace-blob'}).artifact_id


def import_workspace_delivery(artifacts, source_mission_id, delivery_id, target_mission_id, *, actor_id='user'):
    """Copy one completed delivery through an explicit, durable operator grant."""
    if source_mission_id == target_mission_id:
        raise ValueError('Workspace import requires a different target mission')
    if not isinstance(actor_id, str) or not actor_id.strip() or len(actor_id) > 128:
        raise ValueError('Workspace import requires an operator actor')
    target = artifacts.missions.get(target_mission_id)
    if target is None:
        raise MissionStoreError('Workspace import target mission is unavailable')
    # A completed import is an independent snapshot. Return its original receipt
    # on replay even when the source was revoked after the target grant committed.
    for previous in target.worker_deliveries.values():
        source = previous.get('source_delivery') or {}
        if source.get('mission_id') == source_mission_id and source.get('delivery_id') == delivery_id:
            _, verified = _read_manifest(artifacts, target_mission_id, previous['delivery_id'])
            return verified
    manifest, source = _read_manifest(artifacts, source_mission_id, sha(delivery_id))
    source_reference = {'mission_id': source_mission_id, 'delivery_id': delivery_id,
                        'manifest_artifact_id': source['manifest_artifact_id'],
                        'manifest_sha256': source['manifest_sha256']}
    imported_id = digest(canonical({'version': 1, 'source_delivery': source_reference,
                                    'target_mission_id': target_mission_id}))
    total, files = 0, []
    for item in manifest['files']:
        content = artifacts.read_bytes_bounded(source_mission_id, item['artifact_id'], max_bytes=MAX_BYTES)
        total += len(content)
        if total > MAX_BYTES or len(content) != item['size_bytes'] or hashlib.sha256(content).hexdigest() != item['sha256']:
            raise ValueError('Workspace import source content failed verification')
        files.append({**item, 'artifact_id': _put_blob(artifacts, target_mission_id, content)})
    sealed = {**manifest, 'delivery_id': imported_id, 'files': files, 'source_delivery': source_reference}
    stored = artifacts.put_bytes(target_mission_id, canonical(sealed).encode(), producer_id='workspace-import-sealer',
        media_type='application/json', metadata={'kind': 'workspace-import-manifest'})
    receipt = {'version': 1, 'delivery_id': imported_id, 'manifest_artifact_id': stored.artifact_id,
               'manifest_sha256': stored.sha256, 'identity': manifest['identity'], 'status': 'completed',
               'files': files, 'input_delivery_ids': sorted({row['delivery_id'] for row in manifest['input_manifest']['files']}),
               'source_delivery': source_reference}
    from plugins.mission_control.store_deliveries import import_delivery
    import_delivery(artifacts.missions, target_mission_id, receipt, actor_id=actor_id)
    _, verified = _read_manifest(artifacts, target_mission_id, imported_id)
    if verified != receipt:
        raise ValueError('Conflicting workspace import replay')
    return verified


def commit_workspace_delivery(request, config):
    """Store a sealed bundle before stop; an identical retry only returns the original receipt."""
    artifacts, mission, actor, prepared, _, contract = _authorize(request)
    manifest = request['manifest']
    contents = decode_outputs(manifest, contract)
    if manifest['input_manifest_sha256'] != digest(canonical(prepared)):
        raise ValueError('Delivered workspace has different input evidence')
    files = [{'path': name, 'artifact_id': _put_blob(artifacts, mission.mission_id, content),
              'sha256': hashlib.sha256(content).hexdigest(), 'size_bytes': len(content)}
             for name, content in sorted(contents.items())]
    delivery_id = digest(canonical(actor))
    sealed = {'version': 1, 'delivery_id': delivery_id, 'identity': actor, 'plan_sha256': request['plan_sha256'],
              'status': manifest['status'], 'input_manifest': prepared, 'input_manifest_sha256': manifest['input_manifest_sha256'],
              'output_contract': contract, 'output_contract_sha256': manifest['output_contract_sha256'], 'files': files}
    stored = artifacts.put_bytes(mission.mission_id, canonical(sealed).encode(), producer_id='workspace-delivery-sealer',
        media_type='application/json', metadata={'kind': 'workspace-delivery-manifest'})
    receipt = {'version': 1, 'delivery_id': delivery_id, 'manifest_artifact_id': stored.artifact_id,
               'manifest_sha256': stored.sha256, 'identity': actor, 'status': manifest['status'], 'files': files,
               'input_delivery_ids': sorted({item['delivery_id'] for item in prepared['files']})}
    commit_delivery(artifacts.missions, mission.mission_id, receipt)
    # Re-read canonical authority: an idempotent commit cannot undo a concurrent revocation.
    _, verified = _read_manifest(artifacts, mission.mission_id, delivery_id, complete=False)
    if verified != receipt:
        raise ValueError('Conflicting workspace delivery replay')
    return verified


def evaluation_artifacts(artifacts, mission_id, execution):
    """Grade only the exact manifest sealed by this execution, never arbitrary mission blobs."""
    receipt = execution.get('workspace_delivery')
    if not isinstance(receipt, dict):
        raise ValueError('Workspace execution has no sealed delivery receipt')
    manifest, stored = _read_manifest(artifacts, mission_id, receipt['delivery_id'])
    if receipt != stored or stored['identity'] != identity(execution['identity']):
        raise ValueError('Workspace delivery belongs to another execution')
    # Revalidate input authority, including revocation after worker completion.
    inputs, _ = resolve_inputs(artifacts, mission_id, [
        {key: row[key] for key in ('delivery_id', 'source_path', 'path')}
        for row in manifest['input_manifest']['files']])
    if inputs != manifest['input_manifest']:
        raise ValueError('Workspace input evidence changed before evaluation')
    result, total = [], 0
    for item in manifest['files']:
        content = artifacts.read_bytes_bounded(mission_id, item['artifact_id'], max_bytes=MAX_BYTES)
        total += len(content)
        if total > MAX_BYTES or len(content) != item['size_bytes'] or hashlib.sha256(content).hexdigest() != item['sha256']:
            raise ValueError('Workspace output failed evaluation verification')
        result.append({**item, 'media_type': 'application/octet-stream', 'content_base64': base64.b64encode(content).decode('ascii')})
    return result
