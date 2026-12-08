"""A worker launched by the real Kanban dispatcher writes into its chat mission ledger."""

import hashlib
import json
from threading import Event

import pytest

from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.consolidation import MissionConsolidator
from plugins.mission_control.file_completion import reconcile_completed_files
from plugins.mission_control.learning import LearningLab
from plugins.mission_control.store import MissionStore
from tests.e2e.core.kanban._helpers import Board, wait_until
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall


@pytest.mark.live_system_guard_bypass
@pytest.mark.parametrize("outcome, assignee", [
    ("verified", "default"), ("corrected", "default"), ("missing", "default"),
    ("modified", "default"), ("symlink", "default"), ("free_text", "default"),
    ("verified", "report-writer"),
])
def test_chat_worker_finishes_only_independently_verified_file(tmp_path, monkeypatch, outcome, assignee):
    from run_agent import AIAgent

    report = tmp_path / "report.md"
    content = "Totais conferidos: 42\n"
    digest = hashlib.sha256(content.encode()).hexdigest()
    criterion = (f'o arquivo "{report}" tenha SHA-256 {digest}'
                 if outcome != "free_text" else "o relatório seja confiável")
    blocked = outcome in {"missing", "modified", "symlink"}
    wrong_content = content + "\n"
    wrong_digest = hashlib.sha256(wrong_content.encode()).hexdigest()
    rejected = []
    worker_started = Event()
    proposed_criterion = f'o arquivo "{report}" tenha SHA-256 {"0" * 64}'
    start_request = ("Crie uma missão para preparar o relatório de vendas. "
                     f"O critério é que {criterion}.")
    task_request = "Adicione uma tarefa à missão para gravar o relatório."
    objective = "preparar o relatório de vendas"
    task_body = f"Grave o relatório em {report}."

    def reply(record):
        messages = record["body"]["messages"]
        user_message = next((str(row.get("content")) for row in reversed(messages)
                             if row.get("role") == "user"), "")
        if task_request in user_message:
            if messages[-1]["role"] == "tool":
                return Text("Tarefa registrada.")
            return ToolCall("tool_call", {"calls": [{
                "name": "nara_mission_task_add", "arguments": {
                    "title": "Gravar relatório", "body": task_body, "assignee": assignee,
                },
            }]})
        if start_request in user_message:
            if messages[-1]["role"] == "tool":
                return Text("Missão iniciada.")
            return ToolCall("tool_call", {"calls": [{
                "name": "nara_mission_start", "arguments": {
                    "objective": objective, "completion_criteria": [proposed_criterion],
                },
            }]})
        if not any("work kanban task" in str(message.get("content", "")) for message in messages):
            return Text(json.dumps({"verdict": "done", "reason": "fixture"}))
        tool_results = [message for message in messages if message["role"] == "tool"]
        if not tool_results:
            worker_started.set()
            initial_content = wrong_content if outcome == "corrected" else content
            return ToolCall("write_file", {"path": str(report), "content": initial_content})
        if len(tool_results) == 1:
            if outcome == "missing":
                report.unlink()
            if outcome == "modified":
                report.write_text("Alterado depois da execução.", encoding="utf-8")
            if outcome == "symlink":
                other = report.with_name("other-report.md")
                report.rename(other)
                report.symlink_to(other)
            return ToolCall("kanban_complete", {"summary": "Relatório gravado"})
        if len(tool_results) == 2 and (blocked or outcome == "corrected"):
            rejected.append((str(tool_results[-1]["content"]), board.task(task_id)["status"]))
            if blocked:
                return ToolCall("kanban_block", {"reason": "A verificação do arquivo falhou."})
            return ToolCall("write_file", {"path": str(report), "content": content})
        if len(tool_results) == 3 and outcome == "corrected":
            return ToolCall("kanban_complete", {"summary": "Arquivo corrigido"})
        return Text("Relatório entregue.")

    with FakeLLMServer(reply, aux=lambda _: Text('{"verdict": "done", "reason": "fixture"}')) as server:
        board = Board(tmp_path, server.base_url)
        if assignee != "default":
            profile = board.nara_home / "profiles" / assignee
            profile.mkdir(parents=True)
            (profile / "profile.yaml").write_text("description: Write reports\n", encoding="utf-8")
            (profile / "config.yaml").write_text(
                "model:\n  provider: custom\n"
                f"  base_url: {server.base_url}\n  default: fake-model\n"
                "  context_length: 128000\n"
                "agent:\n  api_max_retries: 1\n"
                "updates:\n  check: false\n"
                "kanban:\n  dispatch_in_gateway: false\n", encoding="utf-8")
            (profile / ".env").write_text("OPENAI_API_KEY=sk-fake-e2e\n", encoding="utf-8")
        monkeypatch.setenv("NARA_HOME", str(board.nara_home))
        monkeypatch.setenv("NARA_KANBAN_HOME", str(board.nara_home))
        try:
            agent = AIAgent(provider="custom", base_url=server.base_url, api_key="fixture",
                            model="fake-model", quiet_mode=True, max_iterations=4,
                            skip_context_files=True, skip_memory=True, save_trajectories=False,
                            enabled_toolsets=["mission_control"], session_id="mission-chat")
            started = agent.run_conversation(start_request)
            linked = agent.run_conversation(task_request, conversation_history=started["messages"])
            store = MissionStore.open_default()
            mission, = store.list()
            assert mission.objective == objective, started
            contract = mission.constraints.get("local_file_completion")
            if outcome == "free_text":
                assert contract is None
            else:
                assert contract["path"] == str(report)
                assert contract["sha256"] == digest
            task_id, = mission.task_states
            assert board.task(task_id)["status"] == "ready", linked

            dispatch = board.dispatch()
            assert [row["task_id"] for row in dispatch["spawned"]] == [task_id], dispatch
            # A fresh gateway and worker can spend most of the dispatch window
            # importing before sending their first request on a busy host.
            assert worker_started.wait(timeout=75), board.diag(task_id)
            try:
                wait_until(lambda: board.task(task_id)["status"] in {"done", "blocked"},
                           35, "real worker result")
            except AssertionError as exc:
                raise AssertionError(board.diag(task_id)) from exc
            terminal_status = "blocked" if blocked else "done"
            assert board.task(task_id)["status"] == terminal_status, board.diag(task_id)
            if blocked or outcome == "corrected":
                (message, status_at_rejection), = rejected
                assert status_at_rejection == "running"
                assert "SHA-256" in message
                assert digest in message
                assert "kanban_complete" in message
                if outcome == "corrected":
                    assert wrong_digest in message
            wait_until(lambda: board.events(task_id, "worker_result"), 5, "worker result")
            run, = board.runs(task_id)
            assert run["outcome"] == ("blocked" if blocked else "completed")
            wait_until(lambda: store.get(mission.mission_id).task_states[task_id] == terminal_status,
                       5, "mission task status sync")
            current = store.get(mission.mission_id)
            writes = [event.payload["receipt"] for event in store.events(mission.mission_id)
                      if event.event_type == "mission.receipt_prepared"
                      and event.payload["receipt"]["tool"] == "write_file"]
            assert [row["expected_effect"]["sha256"] for row in writes] == (
                [wrong_digest, digest] if outcome == "corrected" else [digest])
            receipt = current.receipts[writes[-1]["receipt_id"]]
            assert receipt["task_id"] == task_id
            admitted, = board.events(task_id, "owner_admitted")
            assert admitted["run_id"] == run["id"]
            grant = admitted["payload"]["mission_admission"]
            assert grant["task_id"] == task_id and grant["run_id"] == run["id"]
            assert grant["context_grant"]["source"] == "kanban-policy-v1"
            assert len(grant["context_grant"]["sha256"]) == 64
            assert grant["context_grant"]["size_bytes"] > 0
            assert current.run_admissions[grant["admission_id"]]["status"] == "revoked"
            assert receipt["agent_id"] == admitted["payload"]["session_id"]
            assert receipt["effect_status"] == "confirmed"
            assert receipt["expected_effect"]["path"] == str(report)
            assert receipt["expected_effect"]["sha256"] == digest
            assert current.completion_criteria == [criterion]
            if outcome in {"verified", "corrected"}:
                wait_until(lambda: store.get(mission.mission_id).status == "completed",
                           5, "independently verified mission completion")
                current = store.get(mission.mission_id)
                events = store.events(mission.mission_id)
                complete_settlement = next(event.sequence for event in events
                                           if event.event_type == "mission.receipt_settled"
                                           and event.payload["receipt"]["tool"] == "kanban_complete")
                terminal = next(event.sequence for event in events
                                if event.event_type == "mission.status_changed"
                                and event.payload["status"] == "completed")
                assert complete_settlement < terminal
                assert report.read_text(encoding="utf-8") == content
                verification, = current.verifications.values()
                assert verification["status"] == "pass"
                assert verification["executor_id"] == receipt["agent_id"]
                assert verification["verifier_id"] != receipt["agent_id"]
                artifact_id, = verification["evidence_artifact_ids"]
                evidence = json.loads(ArtifactStore.open_default().read_bytes(current.mission_id, artifact_id))
                assert evidence["task_id"] == task_id
                assert evidence["receipt_id"] == receipt["receipt_id"]
                assert evidence["evidence_reference"] == f"sha256:{digest}"
                assert evidence["path"] == str(report)
            else:
                assert current.status == "running"
                assert not current.verifications
            reconcile_completed_files(store)
            assert store.get(mission.mission_id) == current
            if outcome == "corrected":
                memory = TemporalMemoryStore(tmp_path / "learning-memory.db")
                lab = LearningLab(store, memory, tmp_path / "candidates", tmp_path / "skills")
                consolidator = MissionConsolidator(store, lab, tmp_path / "consolidation.db")
                learned = consolidator.run_once()
                assert len(learned["created"]) == 1
                candidate = lab.load(learned["created"][0]["candidate_id"])
                assert candidate.status == "candidate"
                assert any("SHA-256" in step for step in candidate.steps)
                assert all(str(report) not in step and content not in step
                           for step in candidate.steps)
                assert memory.get(f"procedure:{candidate.candidate_id}")["status"] == "candidate"
        finally:
            board.kill_workers()


def test_file_reconciliation_retries_storage_failure_and_concurrent_ticks(tmp_path, monkeypatch, caplog):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from plugins.mission_control import file_completion
    from plugins.mission_control.contracts import Receipt
    from plugins.mission_control.mission_surface import start_mission_tool
    from plugins.mission_control.receipts import ReceiptStore

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    output = tmp_path / "report.md"
    content = b"42\n"
    output.write_bytes(content)
    digest = hashlib.sha256(content).hexdigest()
    request = (f'Crie uma missão para preparar o relatório. O critério é que o arquivo '
               f'"{output}" tenha SHA-256 {digest}.')
    started = start_mission_tool("ignored", ["ignored"], session_id="chat", tool_call_id="start",
                                 user_task=request)
    mission_id = started["mission_id"]
    store = MissionStore.open_default()
    store.request_task(mission_id, "request", {"title": "Prepare report"})
    mission = store.link_task(mission_id, "request", "card", "done")
    receipts = ReceiptStore(store)
    receipts.prepare(Receipt(mission_id=mission_id, receipt_id="write", task_id="card",
                             intention="write the report", agent_id="worker", tool="write_file",
                             target=str(output), idempotency_key="write-effect",
                             expected_effect=mission.constraints["local_file_completion"]))
    receipts.settle(mission_id, "write", "confirmed", idempotency_key="confirm-write")

    def storage_unavailable(*args, **kwargs):
        raise OSError("fixture storage failure")

    with monkeypatch.context() as fault:
        fault.setattr(ArtifactStore, "put_bytes", storage_unavailable)
        reconcile_completed_files(store)
    assert "File completion deferred" in caplog.text
    assert store.get(mission_id).status == "running"
    assert not store.get(mission_id).verifications

    overlap = Barrier(2)
    original = file_completion.observe_local_file_write

    def observe(receipt, **kwargs):
        evidence = original(receipt, **kwargs)
        overlap.wait(timeout=5)
        return evidence

    monkeypatch.setattr(file_completion, "observe_local_file_write", observe)
    with ThreadPoolExecutor(max_workers=2) as executor:
        attempts = [executor.submit(reconcile_completed_files, store) for _ in range(2)]
        for attempt in attempts:
            attempt.result(timeout=10)
    current = store.get(mission_id)
    assert current.status == "completed"
    assert len(current.verifications) == len(current.artifacts) == 1
    assert [event.payload.get("status") for event in store.events(mission_id)
            if event.event_type == "mission.status_changed"] == [
                "planned", "running", "verifying", "completed",
            ]


def test_file_completion_waits_for_pending_kanban_receipt(tmp_path, monkeypatch):
    from plugins.mission_control.contracts import Receipt
    from plugins.mission_control.mission_surface import start_mission_tool
    from plugins.mission_control.receipts import ReceiptStore

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    output = tmp_path / "report.md"
    output.write_bytes(b"42\n")
    digest = hashlib.sha256(output.read_bytes()).hexdigest()
    request = (f'Crie uma missão para preparar o relatório. O critério é que o arquivo '
               f'"{output}" tenha SHA-256 {digest}.')
    mission_id = start_mission_tool("ignored", ["ignored"], session_id="chat",
                                    tool_call_id="start", user_task=request)["mission_id"]
    store = MissionStore.open_default()
    store.request_task(mission_id, "request", {"title": "Prepare report"})
    mission = store.link_task(mission_id, "request", "card", "done")
    receipts = ReceiptStore(store)
    receipts.prepare(Receipt(mission_id=mission_id, receipt_id="write", task_id="card",
                             intention="write report", agent_id="worker", tool="write_file",
                             target=str(output), idempotency_key="write-effect",
                             expected_effect=mission.constraints["local_file_completion"]))
    receipts.settle(mission_id, "write", "confirmed", idempotency_key="confirm-write")
    receipts.prepare(Receipt(mission_id=mission_id, receipt_id="complete", task_id="card",
                             intention="complete card", agent_id="worker", tool="kanban_complete",
                             target="card", idempotency_key="complete-effect"))

    reconcile_completed_files(store)
    pending = store.get(mission_id)
    assert pending.status == "running"
    assert not pending.verifications

    receipts.settle(mission_id, "complete", "confirmed", idempotency_key="confirm-complete")
    reconcile_completed_files(store)
    assert store.get(mission_id).status == "completed"
