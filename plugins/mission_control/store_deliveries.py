"""Delivery authority lives in the mission event log, independently of blob deduplication."""

from dataclasses import replace

from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
from plugins.mission_control.delivery_contracts import identity, sha
from plugins.mission_control.store import MissionStoreError


def reduce_delivery(current, event):
    payload = event.payload
    key = sha(payload['delivery_id'])
    state = current.worker_deliveries
    if event.event_type == 'mission.worker_delivery_revoked':
        if key not in state:
            raise MissionStoreError('Cannot revoke an unknown worker delivery')
        row = {**state[key], 'revoked': True}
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
