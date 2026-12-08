"""Mission Store is the durable authority for an exact Kanban run grant."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
import json
import sqlite3

import pytest

from plugins.mission_control.contracts import Mission, Receipt
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore, MissionStoreError


def _mission(tmp_path, *, capped=False):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="mission", objective="Work", completion_criteria=["done"],
                         budget={"budget_usd": 2.0} if capped else {}))
    store.transition("mission", "planned")
    store.transition("mission", "running")
    store.request_task("mission", "work", {"board": "board", "idempotency_key": "mission:work"})
    store.link_task("mission", "work", "task", "running")
    return store


def _admit(store, run_id, **overrides):
    identity = {"board": "board", "task_id": "task", "profile": "default", "run_id": run_id,
                "claim_lock": f"claim-{run_id}", "creation_key": "mission:work"}
    return store.admit_kanban_run(**(identity | overrides))


def test_exact_run_grant_replays_and_revokes_on_replacement_and_cancel(tmp_path):
    store = _mission(tmp_path)
    context_grant = {"source": "kanban-policy-v1", "sha256": "a" * 64, "size_bytes": 143}
    first = _admit(store, 7, context_grant=context_grant)
    assert first["context_grant"] == context_grant
    assert "claim-7" not in str(store.get("mission").run_admissions)
    assert _admit(store, 7, context_grant=context_grant) == first
    with pytest.raises(MissionStoreError, match="revoked or changed"):
        _admit(store, 7, context_grant={**context_grant, "sha256": "b" * 64})
    assert store.validate_kanban_run(first)
    with pytest.raises(MissionStoreError, match="conflicts"):
        _admit(store, 7, claim_lock="different")

    second = _admit(store, 8)
    assert not store.validate_kanban_run(first)
    assert store.validate_kanban_run(second)
    assert store.verify_projection("mission")
    reopened = MissionStore(store.path)
    assert reopened.validate_kanban_run(second)
    assert reopened.get("mission").run_admissions[first["admission_id"]]["context_grant"] == context_grant
    store.transition("mission", "cancelled")
    assert not reopened.validate_kanban_run(second)
    assert reopened.get("mission").run_admissions[second["admission_id"]]["status"] == "revoked"


def test_pausing_a_mission_revokes_its_run_and_blocks_readmission(tmp_path):
    store = _mission(tmp_path)
    admitted = _admit(store, 7)
    assert store.validate_kanban_run(admitted)

    store.transition("mission", "paused")
    assert not store.validate_kanban_run(admitted)
    with pytest.raises(MissionStoreError, match="mission status"):
        _admit(store, 8)
    with pytest.raises(MissionStoreError, match="mission status"):
        store.prepare_receipt(Receipt(
            receipt_id="paused-effect", mission_id="mission", task_id="task",
            intention="send", agent_id="worker", tool="browser", target="fixture",
            idempotency_key="paused-effect",
        ), fence_runtime_file=True)
    assert store.verify_projection("mission")

    store.transition("mission", "running")
    assert store.validate_kanban_run(_admit(store, 8))


def test_unsettled_effect_and_budget_contract_block_run_grant(tmp_path):
    store = _mission(tmp_path, capped=True)
    with pytest.raises(MissionStoreError, match="budget_unavailable"):
        _admit(store, 7)
    admitted = _admit(store, 7, budget_contract_ready=True)
    ReceiptStore(store).prepare(Receipt(
        receipt_id="effect", mission_id="mission", task_id="task", intention="send",
        agent_id="worker", tool="browser", target="fixture", idempotency_key="effect",
    ))
    assert not store.validate_kanban_run(admitted)
    with pytest.raises(MissionStoreError, match="requires settlement"):
        _admit(store, 8, budget_contract_ready=True)


def test_concurrent_cancellation_never_leaves_a_valid_run_grant(tmp_path):
    store = _mission(tmp_path)
    barrier = Barrier(2)

    def admit():
        barrier.wait()
        try:
            return _admit(MissionStore(store.path), 7)
        except MissionStoreError:
            return None

    def cancel():
        barrier.wait()
        MissionStore(store.path).transition("mission", "cancelled")

    with ThreadPoolExecutor(max_workers=2) as pool:
        admitted, _ = pool.map(lambda fn: fn(), (admit, cancel))
    assert store.get("mission").status == "cancelled"
    if admitted is not None:
        assert not store.validate_kanban_run(admitted)
    assert store.verify_projection("mission")


def test_old_mission_projection_without_run_admissions_reopens(tmp_path):
    store = _mission(tmp_path)
    with sqlite3.connect(store.path) as conn:
        row = conn.execute("SELECT projection_json FROM missions WHERE mission_id='mission'").fetchone()
        projection = json.loads(row[0])
        projection.pop("run_admissions", None)
        conn.execute("UPDATE missions SET projection_json=? WHERE mission_id='mission'", (json.dumps(projection),))
    reopened = MissionStore(store.path)
    assert reopened.get("mission").run_admissions == {}
    assert reopened.verify_projection("mission")
