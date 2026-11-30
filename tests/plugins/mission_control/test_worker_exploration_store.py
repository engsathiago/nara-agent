"""Mission-wide exploration credits survive concurrency, replay, and reconstruction."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import IdempotencyConflictError, MissionStore, MissionStoreError
from plugins.mission_control.workers import WorkerLeaseService


def _store(tmp_path):
    store = MissionStore(tmp_path / 'missions.db')
    store.create(Mission(mission_id='mission', objective='Compare workers', completion_criteria=['verified'],
                         status=MissionStatus.RUNNING, goal_ref={'session_id': 'parent'}))
    return store


def _baseline(store, index):
    worker = f'worker-{index}'
    token = f'{index:048x}'
    WorkerLeaseService(store).claim('mission', worker, worker, lease_id='delegate:' + worker,
        delegate_spec={'source': 'scoped_memory', 'parent_session_id': 'parent', 'worker_id': worker,
                       'child_session_id': None, 'parent_worker_id': None})
    store.record_worker_baseline('mission', worker_id=worker, binding_token=token)
    return worker, token


def _reserve(store, index, **overrides):
    args = dict(reservation_id=f'{index:064x}', parent_session_id='parent', tool_call_id=f'call-{index}',
                task_index=0, plan_sha256='a' * 64, max_fraction=0.25, max_challengers=2,
                participant_configuration_keys=['b' * 64, 'c' * 64])
    args.update(overrides)
    return store.reserve_worker_comparison('mission', **args)


def test_quota_counts_only_admitted_baselines_and_freezes_denials(tmp_path):
    store = _store(tmp_path)
    denied = _reserve(store, 0)
    assert denied['status'] == 'denied'
    assert denied['normal_admitted'] == 0
    for index in range(1, 4):
        worker, token = _baseline(store, index)
        store.record_worker_baseline('mission', worker_id=worker, binding_token=token)
    assert _reserve(store, 0) == denied
    admitted = _reserve(store, 1)
    assert admitted['status'] == 'reserved'
    assert admitted['normal_admitted'] == 3
    assert admitted['challengers_reserved'] == 1
    assert _reserve(store, 2)['status'] == 'denied'
    assert store.verify_projection('mission')
    reopened = MissionStore(store.path)
    reopened.rebuild_projection('mission')
    assert _reserve(reopened, 1) == admitted
    assert _reserve(reopened, 2)['status'] == 'denied'


def test_concurrent_reservations_cannot_overspend_and_uncertain_attempt_stays_spent(tmp_path):
    store = _store(tmp_path)
    for index in range(1, 4):
        _baseline(store, index)
    barrier = Barrier(6)

    def reserve(index):
        barrier.wait(timeout=10)
        return _reserve(MissionStore(store.path), index)

    with ThreadPoolExecutor(max_workers=6) as pool:
        results = list(pool.map(reserve, range(6)))
    assert sum(row['status'] == 'reserved' for row in results) == 1
    winner = next(row for row in results if row['status'] == 'reserved')
    assert _reserve(MissionStore(store.path), int(winner['reservation_id'], 16)) == winner
    for index in range(4, 7):
        _baseline(store, index)
    assert _reserve(store, 20)['status'] == 'reserved'
    for index in range(7, 11):
        _baseline(store, index)
    assert _reserve(store, 21)['reason'] == 'max_challengers_reached'
    assert store.verify_projection('mission')


def test_replay_cannot_change_plan_owner_policy_or_count_unclaimed_worker(tmp_path):
    store = _store(tmp_path)
    with pytest.raises(MissionStoreError, match='admitted'):
        store.record_worker_baseline('mission', worker_id='invented', binding_token='a' * 48)
    worker, _token = _baseline(store, 1)
    with pytest.raises(IdempotencyConflictError):
        store.record_worker_baseline('mission', worker_id=worker, binding_token='a' * 48)
    _reserve(store, 1)
    with pytest.raises(IdempotencyConflictError):
        _reserve(store, 1, plan_sha256='d' * 64)
    with pytest.raises(IdempotencyConflictError, match='slot'):
        _reserve(store, 9, tool_call_id='call-1')
    with pytest.raises(MissionStoreError, match='policy'):
        _reserve(store, 2, max_fraction=0.5)
    with pytest.raises(MissionStoreError, match='owner'):
        _reserve(store, 3, parent_session_id='unrelated')
    assert store.verify_projection('mission')


@pytest.mark.parametrize('value', [True, 0, 1, -0.1, float('nan'), float('inf'), '0.25'])
def test_invalid_fraction_cannot_reserve(tmp_path, value):
    with pytest.raises(ValueError, match='fraction'):
        _reserve(_store(tmp_path), 1, max_fraction=value)


def test_decimal_boundary_and_terminal_mission_do_not_refund_credits(tmp_path):
    store = _store(tmp_path)
    for index in range(9):
        _baseline(store, index)
    receipt = _reserve(store, 1, max_fraction=0.1)
    assert receipt['status'] == 'reserved'
    store.transition('mission', MissionStatus.CANCELLED)
    assert _reserve(store, 1, max_fraction=0.1) == receipt
    assert _reserve(store, 2, max_fraction=0.1)['reason'] == 'mission_terminal'
    assert store.verify_projection('mission')
