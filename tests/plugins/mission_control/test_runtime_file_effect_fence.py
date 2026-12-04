"""A worker snapshot cannot authorize a write after the mission fence changes."""

import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from plugins.mission_control import effect_hooks
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore


@pytest.mark.parametrize("intervening_write", ["cancel", "pending"])
def test_worker_file_intent_checks_the_current_mission(tmp_path, monkeypatch, intervening_write):
    store = MissionStore.open_default()
    mission_id = "mission-1"
    store.create(Mission(mission_id=mission_id, objective="write report",
                         completion_criteria=["report exists"]))
    store.request_task(mission_id, "report", {"title": "report"})
    store.link_task(mission_id, "report", "task-1", "running")
    snapshot_read = Event()
    resume_worker = Event()
    destination = tmp_path / "report.txt"
    resolve_file_effect = effect_hooks._expected_file_effect

    def wait_after_snapshot(tool_name, args, task_id):
        if args["content"] == "stale":
            snapshot_read.set()
            assert resume_worker.wait(timeout=10)
        return resolve_file_effect(tool_name, args, task_id)

    monkeypatch.setattr(effect_hooks, "_expected_file_effect", wait_after_snapshot)

    def prepare(content, session):
        return effect_hooks.pre_tool_call(
            tool_name="write_file", args={"path": str(destination), "content": content},
            task_id="task-1", session_id=session, turn_id="turn-1", tool_call_id="call-1")

    with ThreadPoolExecutor(max_workers=1) as executor:
        stale_worker = executor.submit(prepare, "stale", "stale-worker")
        try:
            assert snapshot_read.wait(timeout=10)
            if intervening_write == "cancel":
                MissionStore.open_default().transition(mission_id, MissionStatus.CANCELLED)
            else:
                assert prepare("first worker", "first-worker") is None
        finally:
            resume_worker.set()
        blocked = stale_worker.result(timeout=10)

    assert blocked["action"] == "error"
    reopened = MissionStore(store.path)
    mission = reopened.get(mission_id)
    assert len(mission.receipts) == (0 if intervening_write == "cancel" else 1)
    # A fresh worker process retries the original call. Use the normal dispatcher
    # so the veto also traverses the post-hook without settling the first intent.
    restarted = subprocess.run(
        [sys.executable, "-c", """
import json
import sys
from model_tools import handle_function_call
from nara_cli import lifecycle
from plugins.mission_control import effect_hooks
from tools.registry import discover_builtin_tools

hooks = {"pre_tool_call": effect_hooks.pre_tool_call, "post_tool_call": effect_hooks.post_tool_call}
lifecycle.has_hook = hooks.__contains__
lifecycle.invoke_hook = lambda name, **kwargs: [hooks[name](**kwargs)] if name in hooks else []
discover_builtin_tools()
result = handle_function_call(
    "write_file", {"path": sys.argv[1], "content": "first worker"}, task_id="task-1",
    session_id="first-worker", turn_id="turn-1", tool_call_id="call-1",
    skip_tool_request_middleware=True, skip_tool_execution_middleware=True)
assert "Mission file write deferred" in json.loads(result)["error"], result
""", str(destination)],
        check=False, capture_output=True, text=True, timeout=30,
    )
    assert restarted.returncode == 0, restarted.stdout + restarted.stderr
    assert not destination.exists()
    assert reopened.get(mission_id).receipts == mission.receipts
    assert reopened.verify_projection(mission_id)
