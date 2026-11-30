"""Production delegate dispatch, lifecycle, mission projection and authenticated Office API."""

from concurrent.futures import ThreadPoolExecutor
import json
import threading

from fastapi.testclient import TestClient
import pytest

from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.delegate_workers import observe_delegate_worker
from plugins.mission_control.store import MissionStore
from tests.fakes.fake_llm_provider import FakeLLMServer, Text
from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home
from tests.waiting import wait_until


def _bind(store, mission_id):
    store.create(Mission(mission_id=mission_id, objective="Observe local delegation",
                         completion_criteria=["independent evidence"]))
    store.transition(mission_id, MissionStatus.PLANNED)
    store.transition(mission_id, MissionStatus.RUNNING)
    store.bind_goal(mission_id, {"session_id": "office-parent"})


def test_child_presence_heartbeat_and_late_completion_stay_on_original_mission(tmp_path, monkeypatch):
    from nara_cli import web_server
    from nara_state import SessionDB
    from run_agent import AIAgent
    from tools.delegate_tool import delegate_task

    received, release = threading.Event(), threading.Event()

    def reply(request):
        body = request.get("body", request)
        if body.get("model") == "child-model":
            received.set()
            if not release.wait(25):
                raise RuntimeError("Fixture inference was never released")
        return Text("DONE")

    with FakeLLMServer(reply) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        store = MissionStore.open_default()
        _bind(store, "original")
        monkeypatch.setattr("tools.delegate_execution_observer._HEARTBEAT_SECONDS", .1)
        db = SessionDB(db_path=home / "state.db")
        db.ensure_session("office-parent", source="cli")
        parent = AIAgent(provider="custom", model="parent-model", base_url=server.base_url, api_key="fixture",
                         session_db=db, session_id="office-parent", quiet_mode=True, platform="cli",
                         skip_background_review=True)
        client = TestClient(web_server.app)
        client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN

        def office():
            response = client.get("/api/plugins/mission-control/state")
            assert response.status_code == 200, response.text
            return response.json()

        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                future = pool.submit(delegate_task, goal="Inspect the local fixture",
                                     background=False, parent_agent=parent)
                try:
                    assert received.wait(20)
                    state = office()
                    assert state["summary"]["workers"] == 1, state["missions"]
                    row = next(m for m in state["missions"] if m["mission_id"] == "original")
                    worker, = row["workers"]
                    assert worker["model"] == "child-model" and worker["presence"] == "active"
                    assert row["tasks"] == [{"task_id": worker["worker_id"], "status": "running"}]
                    wait_until(lambda: store.get("original").leases[worker["lease_id"]]["heartbeat_at"]
                               != worker["claimed_at"], timeout=5, what="heartbeat during blocked inference")
                    store.transition("original", MissionStatus.CANCELLED)
                    _bind(store, "new")
                finally:
                    release.set()
                assert json.loads(future.result(timeout=25))["results"][0]["status"] == "completed"
            rows = {m["mission_id"]: m for m in office()["missions"]}
            assert rows["original"]["tasks"][0]["status"] == "done"
            assert rows["original"]["workers"][0]["status"] == "released"
            assert rows["original"]["status"] == "cancelled"
            assert rows["original"]["verification_counts"] == {}
            assert not rows["new"]["workers"] and not rows["new"]["tasks"]
            assert store.verify_projection("original")
        finally:
            parent.close()
            db.close()
            manager.unload()


@pytest.mark.parametrize("reported,state,lease", [
    ("interrupted", "cancelled", "cancelled"), ("failed", "failed", "released"),
    ("incomplete", "incomplete", "released"), ("timeout", "timeout", "released"),
])
def test_terminal_outcome_and_duplicate_stop(tmp_path, monkeypatch, reported, state, lease):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = MissionStore.open_default()
    _bind(store, "original")
    args = dict(parent_session_id="office-parent", child_session_id="child", worker_id="sa-fixture",
                worker_kind="delegate")
    observe_delegate_worker(phase="start", **args)
    observe_delegate_worker(phase="stop", status=reported, **args)
    count = len(store.events("original"))
    observe_delegate_worker(phase="stop", status=reported, **args)
    observe_delegate_worker(phase="start", **args)
    m = store.get("original")
    assert len(store.events("original")) == count
    assert m.task_states == {"sa-fixture": state}
    assert m.leases["delegate:sa-fixture"]["status"] == lease


def test_nested_delegation_uses_existing_parent_runtime_identity(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = MissionStore.open_default()
    _bind(store, "original")
    observe_delegate_worker(phase="start", parent_session_id="office-parent", worker_id="sa-parent",
                            child_session_id="parent-child-session", worker_kind="delegate")
    observe_delegate_worker(phase="start", parent_session_id="parent-child-session", worker_id="sa-child",
                            parent_worker_id="sa-parent", child_session_id="nested", worker_kind="delegate")
    observe_delegate_worker(phase="start", parent_session_id="unrelated", worker_id="sa-unrelated",
                            parent_worker_id="sa-parent", child_session_id="other", worker_kind="delegate")
    assert store.get("original").task_states == {"sa-parent": "running", "sa-child": "running"}
    assert store.verify_projection("original")


def test_stop_retries_after_heartbeat_wins_compare_and_swap(tmp_path, monkeypatch):
    from plugins.mission_control.workers import WorkerLeaseService

    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    store = MissionStore.open_default()
    _bind(store, "original")
    args = dict(parent_session_id="office-parent", child_session_id="child", worker_id="sa-race",
                worker_kind="delegate")
    observe_delegate_worker(phase="start", **args)
    original = MissionStore.record_lease
    raced = []

    def delayed(self, lease, **kwargs):
        if not raced and kwargs.get("task_observation") == {"state": "done"}:
            raced.append(True)
            WorkerLeaseService(self).heartbeat(lease.mission_id, lease.lease_id)
        return original(self, lease, **kwargs)

    monkeypatch.setattr(MissionStore, "record_lease", delayed)
    observe_delegate_worker(phase="stop", status="completed", **args)
    assert raced and store.get("original").task_states == {"sa-race": "done"}
    assert store.get("original").leases["delegate:sa-race"]["status"] == "released"
    assert store.verify_projection("original")
