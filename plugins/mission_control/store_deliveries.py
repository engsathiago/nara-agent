"""Delivery authority lives in the mission event log, independently of blob deduplication."""

from dataclasses import replace
import uuid

from nara_cli.sqlite_util import transaction
from plugins.mission_control.contracts import MissionEvent, TERMINAL_MISSION_STATUSES
from plugins.mission_control.delivery_contracts import identity, sha
from plugins.mission_control.store import MissionNotFoundError, MissionStoreError, reduce_event


def reduce_delivery(current, event):
    payload = event.payload
    key = sha(payload['delivery_id'])
    state = current.worker_deliveries
    if event.event_type == 'mission.worker_delivery_revoked':
        if key not in state:
            raise MissionStoreError('Cannot revoke an unknown worker delivery')
        row = {**state[key], 'revoked': True}
    elif event.event_type == 'mission.worker_delivery_imported':
        source = payload.get('source_delivery')
        if (current.status in TERMINAL_MISSION_STATUSES or key in state or payload.get('status') != 'completed'
                or payload.get('manifest_artifact_id') not in current.artifacts or not isinstance(source, dict)
                or set(source) != {'mission_id', 'delivery_id', 'manifest_artifact_id', 'manifest_sha256'}
                or not isinstance(source['mission_id'], str) or not source['mission_id']
                or source['mission_id'] == current.mission_id):
            raise MissionStoreError('Workspace import has no valid target or source receipt')
        sha(source['delivery_id'])
        sha(source['manifest_sha256'])
        identity(payload['identity'])
        row = {**payload, 'revoked': False}
    else:
        actor = identity(payload['identity'])
        worker = actor['worker_id']
        spec = current.task_requests.get(worker, {}).get('spec', {})
        if (current.status in TERMINAL_MISSION_STATUSES or current.task_states.get(worker) != 'running'
                or spec.get('parent_session_id') != actor['parent_session_id']):
            raise MissionStoreError('Worker delivery has no active canonical execution')
        if key in state or any(row['identity'] == actor for row in state.values()):
            raise MissionStoreError('Worker dispatch already has a delivery')
        if payload['manifest_artifact_id'] not in current.artifacts or payload['status'] not in ('completed', 'partial'):
            raise MissionStoreError('Worker delivery has no sealed artifact')
        if any(source not in state or state[source].get('revoked') or state[source]['status'] != 'completed'
               for source in payload['input_delivery_ids']):
            raise MissionStoreError('Worker input delivery is no longer authorized')
        row = {**payload, 'revoked': False}
    return replace(current, worker_deliveries={**state, key: row}, updated_at=event.occurred_at,
                   version=current.version + 1)


def commit_delivery(store, mission_id, receipt):
    return store._append(mission_id, 'mission.worker_delivery_committed', receipt,
        actor_id=receipt['identity']['worker_id'], idempotency_key='worker-delivery:' + receipt['delivery_id'])


def revoke_delivery(store, mission_id, delivery_id):
    """Revoke future consumption and replay; immutable output bytes remain audit evidence."""
    return store._append(mission_id, 'mission.worker_delivery_revoked', {'delivery_id': sha(delivery_id)},
        actor_id='workspace-authority', idempotency_key='worker-delivery-revoke:' + delivery_id)


def import_delivery(store, target_mission_id, receipt, *, actor_id):
    """Atomically recheck source authority and persist the explicit target grant."""
    source = receipt['source_delivery']
    with transaction(store._connect(), immediate=True) as conn:
        target = store._projection(conn, target_mission_id)
        if target is None:
            raise MissionNotFoundError(target_mission_id)
        event = MissionEvent(event_id=uuid.uuid4().hex, mission_id=target_mission_id,
            sequence=store._last_sequence(conn, target_mission_id) + 1,
            event_type='mission.worker_delivery_imported', actor_id=actor_id,
            payload=receipt, idempotency_key='worker-delivery-import:' + receipt['delivery_id'])
        if store._idempotent_event(conn, event):
            return target
        origin = store._projection(conn, source['mission_id'])
        row = origin.worker_deliveries.get(source['delivery_id']) if origin else None
        if (row is None or row.get('revoked') or row.get('status') != 'completed'
                or row.get('manifest_artifact_id') != source['manifest_artifact_id']
                or row.get('manifest_sha256') != source['manifest_sha256']):
            raise MissionStoreError('Workspace source delivery is no longer authorized')
        projected = reduce_event(target, event)
        store._insert_event(conn, event)
        store._write_projection(conn, projected, event.sequence)
        return projected
