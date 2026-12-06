"""A replacement Kanban worker sees only independently verified prior browser effects."""

from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, VerificationStatus
from plugins.mission_control.effect_hooks import pre_llm_recovered_effect_context
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


def test_replacement_worker_sees_verified_browser_effect_without_replay_prompt(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="browser-recovery", objective="submit once",
                         completion_criteria=["one submission observed"]))
    store.transition("browser-recovery", "planned")
    store.transition("browser-recovery", "running")
    store.request_task("browser-recovery", "submit", {"title": "submit once"})
    store.link_task("browser-recovery", "submit", "task-1", "running")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr("nara_cli.kanban_provenance.owned_task_id", lambda: "task-1")
    receipts = ReceiptStore(store)
    receipt = receipts.prepare(Receipt(receipt_id="browser-1", mission_id="browser-recovery",
        task_id="task-1", intention="submit", agent_id="dead-worker", tool="browser_exec",
        target="owned form", idempotency_key="browser-effect-1"))

    assert pre_llm_recovered_effect_context(task_id="task-1", session_id="new-worker") is None
    receipts.settle("browser-recovery", receipt.receipt_id, EffectStatus.CONFIRMED,
        observed_result={"submissions": 1}, destination_operation_id="owned-form:submission:1",
        verification_method="independent browser destination observation",
        verification_status=VerificationStatus.PASS, idempotency_key="observe:browser-1")

    context = pre_llm_recovered_effect_context(task_id="task-1", session_id="new-worker")
    assert context is not None
    assert "browser-1" in context["context"]
    assert "do not submit it again" in context["context"]
    assert "owned-form:submission:1" not in context["context"]
    assert pre_llm_recovered_effect_context(task_id="task-1", session_id="dead-worker") is None
    monkeypatch.setattr("nara_cli.kanban_provenance.owned_task_id", lambda: "another-task")
    assert pre_llm_recovered_effect_context(task_id="task-1", session_id="new-worker") is None
