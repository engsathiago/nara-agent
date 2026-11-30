"""Transactional mission-wide credits for controlled worker comparisons.

Reservations are never refunded: a crash after admission cannot prove that the
challenger did not run. Normal credits come only from observed, leased workers.
"""

from dataclasses import replace
from decimal import Decimal
import math
import re
import uuid

from nara_cli.sqlite_util import transaction
from plugins.mission_control.contracts import MissionEvent, TERMINAL_MISSION_STATUSES
from plugins.mission_control.store import IdempotencyConflictError, MissionNotFoundError, MissionStoreError


def _hash(value, length):
    return isinstance(value, str) and re.fullmatch(r'[0-9a-f]{' + str(length) + r'}', value) is not None


def _policy(max_fraction, max_challengers):
    if (type(max_fraction) not in (int, float) or not math.isfinite(max_fraction)
            or not 0 < max_fraction < 1):
        raise ValueError('exploration fraction must be a finite number strictly between zero and one')
    if type(max_challengers) is not int or not 1 <= max_challengers <= 1000:
        raise ValueError('max_challengers must be an integer from 1 to 1000')
    return {'max_fraction': max_fraction, 'max_challengers': max_challengers}


def _request(fields):
    _policy(fields['max_fraction'], fields['max_challengers'])
    for name in ('reservation_id', 'plan_sha256'):
        if not _hash(fields[name], 64):
            raise ValueError(name + ' must be a SHA-256 identity')
    for name in ('parent_session_id', 'tool_call_id'):
        if not isinstance(fields[name], str) or not 1 <= len(fields[name]) <= 512:
            raise ValueError(name + ' must be a bounded nonempty identity')
    if type(fields['task_index']) is not int or not 0 <= fields['task_index'] < 256:
        raise ValueError('task_index must identify an original task')
    keys = fields['participant_configuration_keys']
    if (not isinstance(keys, list) or len(keys) != 2 or keys[0] == keys[1]
            or not all(_hash(key, 64) for key in keys)):
        raise ValueError('comparison requires two distinct configuration keys')
    return fields


def _baseline_state(current, payload):
    worker, token = payload['worker_id'], payload['binding_token']
    if not isinstance(worker, str) or not 1 <= len(worker) <= 256 or not _hash(token, 48):
        raise ValueError('baseline requires a worker and binding token')
    state = current.worker_exploration
    baselines = state.get('baselines', {})
    prior = baselines.get(worker)
    if prior is not None:
        if prior != payload:
            raise IdempotencyConflictError('baseline worker binding changed')
        return state
    if any(row['binding_token'] == token for row in baselines.values()):
        raise IdempotencyConflictError('baseline binding already credited to another worker')
    lease = current.leases.get('delegate:' + worker, {})
    spec = current.task_requests.get(worker, {}).get('spec', {})
    if (current.status in TERMINAL_MISSION_STATUSES or current.task_states.get(worker) != 'running'
            or lease.get('worker_id') != worker or lease.get('task_id') != worker
            or lease.get('status') != 'active' or spec.get('worker_id') != worker
            or spec.get('source') not in {'scoped_memory', 'delegate'}):
        raise MissionStoreError('baseline worker has not been admitted through a native delegate lease')
    return {**state, 'baselines': {**baselines, worker: payload}}


def _receipt(current, request):
    state = current.worker_exploration
    policy = _policy(request['max_fraction'], request['max_challengers'])
    if state.get('policy') is not None and state['policy'] != policy:
        raise MissionStoreError('exploration policy changed within this mission')
    if current.goal_ref.get('session_id') != request['parent_session_id']:
        raise MissionStoreError('comparison parent is not the mission owner')
    slot = ('parent_session_id', 'tool_call_id', 'task_index')
    if any(all(row['request'][key] == request[key] for key in slot)
           for row in state.get('reservations', {}).values()):
        raise IdempotencyConflictError('comparison dispatch slot already reserved')
    normal = len(state.get('baselines', {}))
    reserved = sum(row['receipt']['status'] == 'reserved' for row in state.get('reservations', {}).values())
    reason = None
    if current.status in TERMINAL_MISSION_STATUSES:
        reason = 'mission_terminal'
    elif reserved >= policy['max_challengers']:
        reason = 'max_challengers_reached'
    elif Decimal(reserved + 1) > Decimal(str(policy['max_fraction'])) * Decimal(normal + reserved + 1):
        reason = 'insufficient_normal_admissions'
    return {'version': 1, 'reservation_id': request['reservation_id'],
            'status': 'denied' if reason else 'reserved', 'reason': reason,
            'normal_admitted': normal, 'challengers_reserved': reserved + (reason is None),
            **policy, 'plan_sha256': request['plan_sha256']}


def reduce_exploration(current, event):
    if event.event_type == 'mission.worker_baseline_recorded':
        state = _baseline_state(current, event.payload)
    else:
        request = _request(event.payload['request'])
        receipt = _receipt(current, request)
        if receipt != event.payload['receipt']:
            raise MissionStoreError('comparison receipt does not match mission credits')
        state = current.worker_exploration
        reservations = state.get('reservations', {})
        if request['reservation_id'] in reservations:
            raise IdempotencyConflictError('comparison reservation already recorded')
        state = {**state, 'policy': _policy(request['max_fraction'], request['max_challengers']),
                 'reservations': {**reservations, request['reservation_id']: event.payload}}
    return replace(current, worker_exploration=state, updated_at=event.occurred_at, version=current.version + 1)


def _commit(store, conn, current, event_type, payload, key):
    event = MissionEvent(event_id=uuid.uuid4().hex, mission_id=current.mission_id,
        sequence=store._last_sequence(conn, current.mission_id) + 1, event_type=event_type,
        actor_id='worker-exploration', payload=payload, idempotency_key=key)
    projected = reduce_exploration(current, event)
    store._insert_event(conn, event)
    store._write_projection(conn, projected, event.sequence)
    return projected


def _current(store, conn, mission_id):
    current = store._projection(conn, mission_id)
    if current is None:
        raise MissionNotFoundError(mission_id)
    return current


def record_baseline(store, mission_id, *, worker_id, binding_token):
    payload = {'worker_id': worker_id, 'binding_token': binding_token}
    with transaction(store._connect(), immediate=True) as conn:
        current = _current(store, conn, mission_id)
        updated = _baseline_state(current, payload)
        if updated == current.worker_exploration:
            return current
        return _commit(store, conn, current, 'mission.worker_baseline_recorded', payload,
                       'worker-baseline:' + worker_id)


def reserve_comparison(store, mission_id, **fields):
    request = _request(fields)
    with transaction(store._connect(), immediate=True) as conn:
        current = _current(store, conn, mission_id)
        prior = current.worker_exploration.get('reservations', {}).get(request['reservation_id'])
        if prior is not None:
            if prior['request'] != request:
                raise IdempotencyConflictError('comparison reservation request changed')
            return prior['receipt']
        payload = {'request': request, 'receipt': _receipt(current, request)}
        _commit(store, conn, current, 'mission.worker_comparison_reserved', payload,
                'worker-comparison:' + request['reservation_id'])
        return payload['receipt']
