from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
import multiprocessing
from dataclasses import replace

import pytest

from plugins.mission_control.contracts import LeaseStatus, Mission
from plugins.mission_control.store import MissionStore, MissionStoreError
from plugins.mission_control.workers import WorkerLeaseService


def test_concurrent_claims_have_one_winner(tmp_path):
    path = tmp_path / "missions.db"
    store = MissionStore(path)
    store.create(Mission(mission_id="m", objective="build", completion_criteria=["built"]))
    barrier = Barrier(2)

    def claim(worker):
        independent = MissionStore(path)
        original = independent.record_lease

        def synchronized(lease, **kwargs):
            barrier.wait(timeout=10)
            return original(lease, **kwargs)

        independent.record_lease = synchronized
        try:
            return WorkerLeaseService(independent).claim("m", "t", worker).worker_id
        except MissionStoreError:
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(claim, ["first", "second"]))
    assert sum(value is not None for value in results) == 1
    assert len([lease for lease in WorkerLeaseService(store).leases("m")
                if lease.status is LeaseStatus.ACTIVE]) == 1
    assert store.reconstruct("m").to_dict() == store.get("m").to_dict()


def test_stale_heartbeat_cannot_revive_released_lease(tmp_path):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="m", objective="build", completion_criteria=["built"]))
    service = WorkerLeaseService(store)
    lease = service.claim("m", "t", "first")
    independent = WorkerLeaseService(MissionStore(store.path))
    original = store.record_lease

    def release_first(updated, **kwargs):
        independent.release("m", lease.lease_id)
        return original(updated, **kwargs)

    store.record_lease = release_first
    try:
        service.heartbeat("m", lease.lease_id, now=datetime.now(UTC))
    except MissionStoreError:
        pass
    assert service.get("m", lease.lease_id).status is LeaseStatus.RELEASED


def _process_claim(path, worker, barrier, results):
    store = MissionStore(path)
    original = store.record_lease

    def synchronized(lease, **kwargs):
        if kwargs["idempotency_key"].startswith("lease-claim:"):
            barrier.wait(timeout=20)
        return original(lease, **kwargs)

    store.record_lease = synchronized
    try:
        lease = WorkerLeaseService(store).claim(
            "m", "t", worker, now=datetime(2026, 1, 1, 0, 1, tzinfo=UTC))
        results.put(("won", lease.worker_id))
    except MissionStoreError:
        results.put(("lost", worker))


@pytest.mark.parametrize("reclaim", [False, True])
def test_independent_processes_claim_once(tmp_path, reclaim):
    path = tmp_path / "missions.db"
    store = MissionStore(path)
    store.create(Mission(mission_id="m", objective="build", completion_criteria=["built"]))
    if reclaim:
        WorkerLeaseService(store).claim(
            "m", "t", "old", ttl_seconds=1, now=datetime(2026, 1, 1, tzinfo=UTC))
    ctx = multiprocessing.get_context("spawn")
    barrier, results = ctx.Barrier(2), ctx.Queue()
    processes = [ctx.Process(target=_process_claim, args=(path, worker, barrier, results))
                 for worker in ("first", "second")]
    try:
        for process in processes:
            process.start()
        outcomes = [results.get(timeout=30) for _ in processes]
        for process in processes:
            process.join(timeout=10)
            assert process.exitcode == 0
        assert sorted(result[0] for result in outcomes) == ["lost", "won"]
        leases = WorkerLeaseService(store).leases("m")
        assert sum(lease.status is LeaseStatus.ACTIVE for lease in leases) == 1
        assert sum(lease.status is LeaseStatus.EXPIRED for lease in leases) == int(reclaim)
        assert store.reconstruct("m").to_dict() == store.get("m").to_dict()
    finally:
        for process in processes:
            if process.is_alive():
                process.terminate()
                process.join(timeout=5)
        results.close()


def test_stale_expiry_does_not_discard_new_heartbeat(tmp_path):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="m", objective="build", completion_criteria=["built"]))
    service = WorkerLeaseService(store)
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    lease = service.claim("m", "t", "worker", ttl_seconds=10, now=moment)
    independent = WorkerLeaseService(MissionStore(store.path))
    original = store.record_lease

    def heartbeat_first(updated, **kwargs):
        independent.heartbeat("m", lease.lease_id, now=moment.replace(second=5))
        return original(updated, **kwargs)

    store.record_lease = heartbeat_first
    assert service.expire("m", now=moment.replace(second=11)) == []
    assert service.get("m", lease.lease_id).status is LeaseStatus.ACTIVE


def test_replayed_heartbeat_reports_current_terminal_state(tmp_path):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="m", objective="build", completion_criteria=["built"]))
    service = WorkerLeaseService(store)
    moment = datetime(2026, 1, 1, tzinfo=UTC)
    lease = service.claim("m", "t", "worker", now=moment)
    service.heartbeat("m", lease.lease_id, now=moment.replace(second=1))
    terminal = service.release("m", lease.lease_id)
    event_count = len(store.events("m"))
    service.get = lambda *_: lease
    replay = service.heartbeat("m", lease.lease_id, now=moment.replace(second=1))
    assert replay.status is LeaseStatus.RELEASED
    assert len(store.events("m")) == event_count
    with pytest.raises(MissionStoreError, match="terminal worker lease"):
        store.record_lease(replace(terminal, status=LeaseStatus.ACTIVE),
                           expected_lease=terminal, idempotency_key="revive")
