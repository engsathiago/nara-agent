from __future__ import annotations

import hashlib
import json

from plugins.mission_control import effect_hooks
from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.contracts import Mission, Receipt
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore


def _linked_store(tmp_path):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(
        mission_id="mission-1", objective="write report", completion_criteria=["report exists"],
    ))
    store.request_task("mission-1", "write", {"title": "write report"})
    store.link_task("mission-1", "write", "task-1", "todo")
    return store


def test_real_hook_pair_persists_and_settles_tool_receipt(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ledger))

    effect_hooks.pre_tool_call(
        tool_name="write_file",
        args={"path": "/tmp/report.txt", "content": "done"},
        task_id="task-1",
        session_id="worker-1",
        tool_call_id="call-1",
        turn_id="turn-1",
    )
    pending = store.get("mission-1")
    receipt = next(iter(pending.receipts.values()))
    assert receipt["effect_status"] == "pending"

    effect_hooks.post_tool_call(
        tool_name="write_file",
        result={"status": "ok"},
        task_id="task-1",
        session_id="worker-1",
        tool_call_id="call-1",
        turn_id="turn-1",
        status="ok",
        duration_ms=12,
    )

    settled = store.get("mission-1")
    receipt = next(iter(settled.receipts.values()))
    assert receipt["effect_status"] == "confirmed"
    assert receipt["observed_result"]["duration_ms"] == 12
    assert [event["kind"] for event in ledger.events("mission-1")] == [
        "tool.started", "tool.completed",
    ]
    assert {event["turn_id"] for event in ledger.events("mission-1")} == {"turn-1"}


def test_kanban_tool_intent_requires_current_run_and_stays_settleable_after_cancel(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="mission-1", objective="work", completion_criteria=["done"]))
    store.transition("mission-1", "planned")
    store.transition("mission-1", "running")
    store.request_task("mission-1", "work", {"board": "default", "idempotency_key": "mission:work"})
    store.link_task("mission-1", "work", "task-1", "ready")
    store.admit_kanban_run(board="default", task_id="task-1", profile="default",
                           run_id=7, claim_lock="claim-7", creation_key="mission:work")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default",
                        classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))
    for key, value in {"NARA_KANBAN_TASK": "task-1", "NARA_KANBAN_BOARD": "default",
                       "NARA_KANBAN_RUN_ID": "7", "NARA_KANBAN_CLAIM_LOCK": "claim-7",
                       "NARA_PROFILE": "default"}.items():
        monkeypatch.setenv(key, value)

    def prepare(call_id):
        return effect_hooks.pre_tool_call(tool_name="terminal", args={"command": "echo hi"},
            task_id="task-1", session_id="worker-1", tool_call_id=call_id, turn_id="turn-1")

    monkeypatch.setenv("NARA_KANBAN_CLAIM_LOCK", "wrong-claim")
    assert prepare("wrong-claim")["action"] == "error"
    assert not store.get("mission-1").receipts
    monkeypatch.setenv("NARA_KANBAN_CLAIM_LOCK", "claim-7")
    assert prepare("call-1") is None
    assert prepare("call-2") is None  # independent in-flight tools stay possible
    replay = prepare("call-1")
    assert replay["action"] == "error"  # replay cannot dispatch twice
    effect_hooks.post_tool_call(tool_name="terminal", status="blocked",
        error_type="plugin_block", error_message=replay["message"],
        task_id="task-1", session_id="worker-1", tool_call_id="call-1", turn_id="turn-1")
    assert all(row["effect_status"] == "pending" for row in store.get("mission-1").receipts.values())
    assert len(store.get("mission-1").receipts) == 2
    store.transition("mission-1", "cancelled")
    assert prepare("call-3")["action"] == "error"
    assert len(store.get("mission-1").receipts) == 2
    effect_hooks.post_tool_call(tool_name="terminal", result="done", status="ok",
        task_id="task-1", session_id="worker-1", tool_call_id="call-1", turn_id="turn-1")
    assert any(row["effect_status"] == "confirmed" for row in store.get("mission-1").receipts.values())


def test_reused_model_call_id_cannot_merge_two_worker_runs(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ledger))
    for session in ("worker-session-a", "worker-session-b"):
        fields = {"tool_name": "write_file", "task_id": "task-1", "session_id": session,
                  "turn_id": "turn-1", "tool_call_id": "call-0"}
        effect_hooks.pre_tool_call(args={"path": "/tmp/report.txt"}, **fields)
        effect_hooks.post_tool_call(result={"session": session}, status="ok", **fields)

    mission = store.get("mission-1")
    assert len(mission.receipts) == 2
    assert {item["agent_id"] for item in mission.receipts.values()} == {"worker-session-a", "worker-session-b"}
    events = ledger.events("mission-1")
    assert len(events) == 4
    assert {item["session_id"] for item in events} == {"worker-session-a", "worker-session-b"}


def test_pre_upgrade_receipt_settles_only_from_its_original_session(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default",
                        classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))
    digest = hashlib.sha256(b"mission-1\0task-1\0call-legacy").hexdigest()
    receipt_id = f"tool:{digest}"
    store.prepare_receipt(Receipt(
        receipt_id=receipt_id, mission_id="mission-1", task_id="task-1",
        intention="execute tool terminal", agent_id="worker-session-a", tool="terminal",
        target="run", idempotency_key="tool-call:call-legacy", adapter_version="runtime-hook-v1"))
    fields = {"tool_name": "terminal", "task_id": "task-1", "tool_call_id": "call-legacy",
              "turn_id": "turn-1", "result": "done", "status": "ok"}
    effect_hooks.post_tool_call(session_id="worker-session-b", **fields)
    assert store.get("mission-1").receipts[receipt_id]["effect_status"] == "pending"
    effect_hooks.post_tool_call(session_id="worker-session-a", **fields)
    assert store.get("mission-1").receipts[receipt_id]["effect_status"] == "confirmed"


def test_large_runtime_result_becomes_content_addressed_artifact(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(effect_hooks, "LARGE_RESULT_BYTES", 8)
    monkeypatch.setattr(
        ExperienceLedger, "open_default", classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))
    common = {
        "tool_name": "terminal",
        "task_id": "task-1",
        "session_id": "worker-1",
        "tool_call_id": "call-large",
    }

    effect_hooks.pre_tool_call(args={"command": "generate"}, **common)
    effect_hooks.post_tool_call(result="large tool output", status="ok", **common)

    mission = store.get("mission-1")
    receipt = next(iter(mission.receipts.values()))
    assert len(receipt["artifact_ids"]) == 1
    assert receipt["artifact_ids"][0] in mission.artifacts


def test_cancelled_runtime_effect_stays_unknown(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(
        ExperienceLedger, "open_default", classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))
    common = {
        "tool_name": "terminal",
        "task_id": "task-1",
        "session_id": "worker-1",
        "tool_call_id": "call-cancelled",
    }

    effect_hooks.pre_tool_call(args={"command": "external write"}, **common)
    effect_hooks.post_tool_call(
        result={"error": "interrupted"}, status="cancelled", error_type="interrupt", **common)

    receipt = next(iter(store.get("mission-1").receipts.values()))
    assert receipt["effect_status"] == "unknown"
    gap = CompetenceRegistry(tmp_path / "competence.db").gaps()[0]
    assert gap["category"] == "tool.terminal"
    assert gap["state"] == "open"


def test_computer_click_with_unverifiable_effect_stays_unknown(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ledger))
    fields = {"tool_name": "computer_use", "task_id": "task-1", "session_id": "worker-1",
              "turn_id": "turn-1", "tool_call_id": "click-1"}
    effect_hooks.pre_tool_call(args={"action": "click", "element": 1}, **fields)
    effect_hooks.post_tool_call(
        result=json.dumps({"ok": True, "action": "click", "effect": "unverifiable",
                           "verdict": {"decision": "verify_fresh_state"}}),
        status="ok", **fields)

    receipt = next(iter(store.get("mission-1").receipts.values()))
    assert receipt["effect_status"] == "unknown"
    assert receipt["observed_result"]["status"] == "ok"
    assert receipt["observed_result"]["tool_effect"] == "unverifiable"
    assert receipt["error"] == "tool effect requires independent verification"
    assert ledger.events("mission-1")[-1]["status"] == "unknown"
    gap = CompetenceRegistry(tmp_path / "competence.db").gaps()[0]
    assert gap["category"] == "tool.computer_use"
    assert gap["title"] == "Verify uncertain computer_use effect"


def test_model_tool_dispatch_keeps_unverified_desktop_receipt_unknown(tmp_path, monkeypatch):
    from model_tools import handle_function_call
    from nara_cli import lifecycle, plugins
    from tools.registry import registry

    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default",
                        classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))

    def pre_dispatch(name, args, **ids):
        effect_hooks.pre_tool_call(tool_name=name, args=args, **ids)
        return None, None

    def invoke(name, **kwargs):
        if name == "post_tool_call":
            effect_hooks.post_tool_call(**kwargs)
        return []

    response = json.dumps({"ok": True, "action": "click", "effect": "unverifiable"})
    monkeypatch.setattr(plugins, "_dispatch_pre_tool_call_hooks", pre_dispatch)
    monkeypatch.setattr(lifecycle, "has_hook", lambda name: name == "post_tool_call")
    monkeypatch.setattr(lifecycle, "invoke_hook", invoke)
    monkeypatch.setattr(registry, "dispatch", lambda *_args, **_kwargs: response)

    actual = handle_function_call(
        "computer_use", {"action": "click", "element": 1}, task_id="task-1",
        session_id="worker-1", tool_call_id="click-2", turn_id="turn-2",
        skip_tool_request_middleware=True, skip_tool_execution_middleware=True)

    assert actual == response
    receipt = next(iter(store.get("mission-1").receipts.values()))
    assert receipt["effect_status"] == "unknown"


def test_effect_receipt_redacts_secret_targets(tmp_path, monkeypatch):
    store = _linked_store(tmp_path)
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(
        ExperienceLedger, "open_default",
        classmethod(lambda cls: ExperienceLedger(tmp_path / "ledger.db")))

    effect_hooks.pre_tool_call(
        tool_name="terminal", args={"command": "API_KEY=super-secret run"},
        task_id="task-1", session_id="worker-1", tool_call_id="secret-call")

    receipt = next(iter(store.get("mission-1").receipts.values()))
    assert "super-secret" not in receipt["target"]
    assert "REDACTED" in receipt["target"]


def test_frozen_mission_worker_blocks_effect_when_board_provenance_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_TASK", "task-1")
    monkeypatch.setenv("NARA_KANBAN_MISSION_TASK", "1")
    monkeypatch.delenv("NARA_KANBAN_BOARD", raising=False)

    verdict = effect_hooks.pre_tool_call(
        tool_name="terminal", args={"command": "write output"},
        task_id="task-1", session_id="worker-1", tool_call_id="call-1",
    )

    assert verdict["action"] == "error"
    assert "mission task binding is unavailable" in verdict["message"]
