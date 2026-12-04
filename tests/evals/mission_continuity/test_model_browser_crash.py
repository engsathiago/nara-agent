"""A browser effect after process death requires fresh destination evidence."""

import json
import threading

import pytest

from evals.computer_control_gate.run_gate import _server
from evals.mission_continuity.run_model_browser_crash import (
    CRITERION, MISSION_ID, TASK_ID, _resume_child,
)
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


def _seed(tmp_path, monkeypatch, submissions):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setenv("NARA_HOME", str(profile))
    store = MissionStore.open_default()
    store.create(Mission(mission_id=MISSION_ID, objective=CRITERION,
                         completion_criteria=[CRITERION]), idempotency_key="seed:create")
    store.transition(MISSION_ID, "planned", idempotency_key="seed:planned")
    store.transition(MISSION_ID, "running", idempotency_key="seed:running")
    store.request_task(MISSION_ID, "submit", {"title": CRITERION})
    store.link_task(MISSION_ID, "submit", TASK_ID, "running")
    receipt = Receipt(receipt_id="pending-browser", mission_id=MISSION_ID,
        task_id=TASK_ID, intention="submit owned form", agent_id="killed-model",
        tool="browser_exec", target="owned fixture", idempotency_key="seed:browser")
    ReceiptStore(store).prepare(receipt)
    (tmp_path / "effect-applied.json").write_text(json.dumps({
        "worker_pid": 12345, "receipt_id": receipt.receipt_id,
    }), encoding="utf-8")
    state = {"submissions": submissions}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return store, receipt, server, f"http://127.0.0.1:{server.server_address[1]}/"


def test_recovery_observes_once_and_settles_pending_receipt(tmp_path, monkeypatch):
    store, receipt, server, url = _seed(tmp_path, monkeypatch, 1)
    try:
        outcome = _resume_child(tmp_path, url, browser_read=lambda _url: {
            "success": True, "output": '{"submissions": 1}',
        })
        assert outcome["status"] == "passed"
        assert outcome["mission_status"] == "completed"
        assert outcome["independent_submissions"] == 1
        assert ReceiptStore(store).get(MISSION_ID, receipt.receipt_id).effect_status is EffectStatus.CONFIRMED
        assert store.verify_projection(MISSION_ID)
    finally:
        server.shutdown()
        server.server_close()


def test_recovery_cannot_confirm_browser_claim_without_destination_effect(tmp_path, monkeypatch):
    store, receipt, server, url = _seed(tmp_path, monkeypatch, 0)
    try:
        with pytest.raises(RuntimeError, match="destination did not observe exactly one POST"):
            _resume_child(tmp_path, url, browser_read=lambda _url: {
                "success": True, "output": '{"submissions": 1}',
            })
        assert ReceiptStore(store).get(MISSION_ID, receipt.receipt_id).effect_status is EffectStatus.PENDING
        assert store.get(MISSION_ID).status.value == "running"
    finally:
        server.shutdown()
        server.server_close()


def test_recovery_waits_when_new_process_cannot_read_effect(tmp_path, monkeypatch):
    store, receipt, server, url = _seed(tmp_path, monkeypatch, 1)
    try:
        with pytest.raises(RuntimeError, match="did not re-read the destination"):
            _resume_child(tmp_path, url, browser_read=lambda _url: {
                "success": False, "output": "browser unavailable",
            })
        assert ReceiptStore(store).get(MISSION_ID, receipt.receipt_id).effect_status is EffectStatus.PENDING
        assert store.get(MISSION_ID).status.value == "needs_input"
    finally:
        server.shutdown()
        server.server_close()
