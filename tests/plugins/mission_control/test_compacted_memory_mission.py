"""A running mission can recover a retired fact and prove its use in a deliverable."""

from contextlib import closing
from pathlib import Path
import hashlib
import json
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from agent.conversation_compression import compress_context
from nara_state import SessionDB
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from run_agent import AIAgent


MISSION = "long-review"
SESSION = "long-review-session"
TASK = "deliver-review"
CRITERION = "Deliver the approved code"
MARKER = "orchid-release-checkpoint"


def _agent(db, workspace):
    return AIAgent(
        provider="custom", api_key="test", base_url="http://127.0.0.1:1/v1",
        model="local-test-model", session_db=db, session_id=SESSION, quiet_mode=True,
        platform="cli", enabled_toolsets=["session_search", "file"], max_iterations=6,
        run_budget_seconds=30, skip_context_files=True, skip_memory=True,
        skip_background_review=True, save_trajectories=False, cwd=str(workspace),
    )


def _compact(db, workspace, secret):
    db.create_session(SESSION, "cli", model="local-test-model")
    agent = _agent(db, workspace)
    agent._compression_feasibility_checked = True
    agent.context_compressor.tail_token_budget = 50
    for phase in range(3):
        for page in range(12):
            db.append_message(SESSION, role="user", content=f"Review phase {phase}, page {page}.")
            content = f"Checked page {page}. " + "Routine evidence. " * 200
            if phase == 0 and page == 5:
                content = f"{MARKER}\n{content}\n{'Routine evidence. ' * 40}\napproved delivery code = {secret}"
            row_id = db.append_message(SESSION, role="assistant", content=content)
            if phase == 0 and page == 5:
                source_id = row_id
        history = db.get_messages_as_conversation(SESSION)
        with patch.object(agent.context_compressor, "_generate_summary",
                          return_value="Review continues. Prior details are in the transcript."):
            compressed, _ = compress_context(agent, history, "Review mission", task_id=TASK, force=True)
        assert len(compressed) < len(history)
        live = db.get_messages(SESSION)
        assert len(live) == len(compressed)
        assert secret not in str(live)
    assert agent.context_compressor.compression_count == 3
    return source_id


def _response(*, name=None, arguments=None, content=None):
    tool_calls = []
    if name:
        tool_calls = [SimpleNamespace(
            id=f"call-{uuid4().hex}", type="function",
            function=SimpleNamespace(name=name, arguments=json.dumps(arguments)),
        )]
    return SimpleNamespace(
        model="local-test-model", usage=None,
        choices=[SimpleNamespace(finish_reason="tool_calls" if name else "stop",
                                 message=SimpleNamespace(content=content, tool_calls=tool_calls))],
    )


def _resume(db, workspace, destination, source_id, monkeypatch):
    agent = _agent(db, workspace)
    agent._disable_streaming = True
    calls = []

    def model(request):
        messages = request["messages"]
        calls.append(messages[-1]["role"])
        if len(calls) == 1:
            return _response(name="session_search", arguments={
                "query": f'"{MARKER}"', "role_filter": "assistant",
            })
        if len(calls) == 2:
            discovery = json.loads(messages[-1]["content"])
            assert discovery.get("results"), discovery
            hit = discovery["results"][0]
            assert hit["match_message_id"] == source_id
            # Fetch the archived source row, then derive the write from its observed content.
            return _response(name="session_search", arguments={
                "session_id": hit["session_id"], "around_message_id": hit["match_message_id"],
                "content_offset": 0,
            })
        if len(calls) == 3:
            page = json.loads(messages[-1]["content"])
            next_offset = page.get("next_content_offset")
            if next_offset is None:
                return _response(content="Archive paging unavailable.")
            return _response(name="session_search", arguments={
                "session_id": page["session_id"], "around_message_id": page["around_message_id"],
                "content_offset": next_offset,
            })
        if len(calls) == 4:
            page = json.loads(messages[-1]["content"])
            row, = page["messages"]
            assert row["id"] == source_id and page["content_offset"] > 0
            recovered = row["content"].splitlines()[-1].split(" = ")[-1]
            return _response(name="write_file", arguments={"path": str(destination), "content": recovered + "\n"})
        return _response(content="Review delivered.")

    monkeypatch.setattr(agent, "_interruptible_api_call", model)
    result = agent.run_conversation(
        f"Recover the approved delivery code from {MARKER} and write it to {destination}.",
        conversation_history=db.get_messages_as_conversation(SESSION), task_id=TASK,
    )
    assert result["final_response"] == "Review delivered."
    assert len(calls) == 5


def test_running_mission_recovers_archived_fact_and_delivers_verified_artifact(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    (tmp_path / "config.yaml").write_text(
        "tools:\n  tool_search:\n    enabled: off\n"
        "auxiliary:\n  title_generation:\n    enabled: false\n", encoding="utf-8",
    )
    secret = f"APPROVED-{uuid4().hex}"
    path = tmp_path / "state.db"
    mission_store = MissionStore.open_default()
    mission_store.create(Mission(mission_id=MISSION, objective=CRITERION,
                                 completion_criteria=[CRITERION], session_id=SESSION))
    mission_store.transition(MISSION, "planned")
    mission_store.transition(MISSION, "running")
    mission_store.request_task(MISSION, "delivery", {"title": CRITERION})
    mission_store.link_task(MISSION, "delivery", TASK, "running")
    head = subprocess.run(
        [sys.executable, "-m", "tests.plugins.mission_control.test_compacted_memory_mission",
         str(tmp_path), secret], capture_output=True, text=True, timeout=60, check=False,
    )
    assert head.returncode == 0, head.stdout + head.stderr
    source_id = int(head.stdout.splitlines()[-1])

    destination = tmp_path / "delivery.txt"
    with closing(SessionDB(path)) as restarted:
        assert secret not in str(restarted.get_messages(SESSION))
        _resume(restarted, tmp_path, destination, source_id, monkeypatch)

    missions = MissionStore.open_default()
    resumed = missions.get(MISSION)
    assert resumed.status.value == "running"
    receipt, = [row for row in resumed.receipts.values() if row["tool"] == "write_file"]
    assert receipt["effect_status"] == "confirmed"
    events = ExperienceLedger.open_default().events(MISSION)
    written, = [row for row in events if row["kind"] == "tool.completed" and row["tool"] == "write_file"]
    assert written["event_id"] == f"tool-end:{receipt['receipt_id']}"
    assert written["session_id"] == SESSION
    assert written["task_id"] == TASK
    assert written["turn_id"]
    assert any(row["kind"] == "tool.completed" and row["tool"] == "session_search"
               and row["turn_id"] == written["turn_id"] for row in events)

    delivered = destination.read_bytes()
    assert delivered == f"{secret}\n".encode()
    assert receipt["expected_effect"]["sha256"] == hashlib.sha256(delivered).hexdigest()
    artifacts = ArtifactStore(missions, missions.path.parent / "artifacts")
    artifact = artifacts.put_bytes(MISSION, delivered, producer_id=SESSION, metadata={
        "source_message_id": source_id, "receipt_id": receipt["receipt_id"], "turn_id": written["turn_id"],
    })
    assert artifact.sha256 == receipt["expected_effect"]["sha256"]
    missions.transition(MISSION, "verifying")
    evidence = VerificationService(missions, artifacts).verify_artifact(
        MISSION, CRITERION, artifact.artifact_id, verifier_id="independent-file-check", executor_id=SESSION,
    )
    assert evidence.status.value == "pass"
    assert missions.transition(MISSION, "completed").status.value == "completed"
    assert missions.verify_projection(MISSION)


if __name__ == "__main__":
    workspace = Path(sys.argv[1])
    with closing(SessionDB(workspace / "state.db")) as state:
        print(_compact(state, workspace, sys.argv[2]))
