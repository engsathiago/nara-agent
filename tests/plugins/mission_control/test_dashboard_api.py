from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient

from nara_cli import web_server
from plugins.mission_control import effect_hooks
from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.contracts import LeaseStatus, Mission, MissionStatus
from plugins.mission_control.dashboard import plugin_api
from plugins.mission_control.evolution import EvolutionLab
from plugins.mission_control.fleet import FleetCoordinator
from plugins.mission_control.ledger import ExperienceLedger, OFFICE_ACTIVITY_LIMIT
from plugins.mission_control.policy import PolicyEngine
from plugins.mission_control.privacy import PrivacyControl
from plugins.mission_control.reverse_lab import ReverseEngineeringLab
from plugins.mission_control.store import MissionStore
from plugins.mission_control.trading_lab import TradingLab
from plugins.mission_control.workers import WorkerLeaseService


def test_office_projects_persisted_request_reservations_from_selected_profile(tmp_path, monkeypatch):
    from agent.local_mission_budget import LocalMissionBudgetStore
    from agent.request_cost_budget import _contracts
    from nara_state import SessionDB

    home = tmp_path / "owner"
    monkeypatch.setenv("NARA_HOME", str(home))
    mission_id = "shared-cost-mission"
    store = MissionStore.open_default()
    store.create(Mission(mission_id=mission_id, objective="Reserve two calls",
                         completion_criteria=["Report"], session_id="leader",
                         budget={"budget_usd": .03}))
    store.bind_goal(mission_id, {"session_id": "leader"})
    db = SessionDB(home / "state.db")
    db.create_session("leader", "cli")
    budget = LocalMissionBudgetStore(db, "leader")
    contracts = _contracts([{"contract_id": "primary", "provider": "custom",
                            "base_url": "http://127.0.0.1:9/v1", "model": "fixture",
                            "max_request_cost_usd": .01}])
    budget.open_request_cost_budget(mission_id, 30000, contracts)
    budget.reserve_request_cost(mission_id, "primary", 10000)
    budget.reserve_request_cost(mission_id, "primary", 10000)
    db.close()

    with TestClient(web_server.app, raise_server_exceptions=False) as client:
        client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
        response = client.get("/api/plugins/mission-control/state")
    assert response.status_code == 200
    row = next(row for row in response.json()["missions"] if row["mission_id"] == mission_id)
    assert row["request_cost_ledger"] == {
        "state": "available", "reserved_usd": .02, "remaining_usd": .01}

    other_home = tmp_path / "other"
    monkeypatch.setenv("NARA_HOME", str(other_home))
    MissionStore.open_default().create(Mission(
        mission_id=mission_id, objective="Other profile", completion_criteria=["Report"],
        budget={"budget_usd": .03}))
    other = plugin_api.office_state()["missions"]
    assert next(row for row in other if row["mission_id"] == mission_id)["request_cost_ledger"] == {
        "state": "not_open"}


def test_office_does_not_display_zero_when_request_ledger_cannot_be_read(tmp_path, monkeypatch):
    home = tmp_path / "profile"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    (home / "state.db").write_bytes(b"not a sqlite database")
    MissionStore.open_default().create(Mission(
        mission_id="budget-unavailable", objective="Show degraded ledger",
        completion_criteria=["Report"], budget={"budget_usd": .02}))
    row = plugin_api.office_state()["missions"][0]
    assert row["request_cost_ledger"] == {"state": "unavailable"}


def test_office_state_projects_canonical_stores_without_fake_workers(tmp_path, monkeypatch):
    missions = MissionStore(tmp_path / "missions.db")
    missions.create(Mission(
        mission_id="mission-office", objective="Show real state", completion_criteria=["visible"],
        budget={"budget_usd": .03}))
    missions.request_task("mission-office", "request", {"title": "real task", "parents": ["task-before"]})
    missions.link_task("mission-office", "request", "task-real", "todo")
    competence = CompetenceRegistry(tmp_path / "competence.db")
    competence.record_gap("office.ui", "Connect office", "no projection", impact=2)
    fleet = FleetCoordinator(tmp_path / "fleet", missions)
    evolution = EvolutionLab(tmp_path / "evolution")
    trading = TradingLab(tmp_path / "trading.db")
    reverse_lab = ReverseEngineeringLab(tmp_path / "reverse.db", plugin_root=tmp_path / "rea")
    policy = PolicyEngine(tmp_path / "policy.db")
    privacy = PrivacyControl(tmp_path / "privacy.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: missions))
    monkeypatch.setattr(CompetenceRegistry, "open_default", classmethod(lambda cls: competence))
    monkeypatch.setattr(FleetCoordinator, "open_default", classmethod(lambda cls: fleet))
    monkeypatch.setattr(EvolutionLab, "open_default", classmethod(lambda cls: evolution))
    monkeypatch.setattr(TradingLab, "open_default", classmethod(lambda cls: trading))
    monkeypatch.setattr(
        ReverseEngineeringLab, "open_default", classmethod(lambda cls: reverse_lab))
    monkeypatch.setattr(PolicyEngine, "open_default", classmethod(lambda cls: policy))
    monkeypatch.setattr(PrivacyControl, "open_default", classmethod(lambda cls: privacy))

    state = plugin_api.office_state()

    assert state["authority"] == "mission_control"
    assert state["summary"]["missions"] == 1
    assert state["summary"]["workers"] == 0
    assert state["missions"][0]["worker_budget_usd"] == .03
    assert state["missions"][0]["tasks"] == [{
        "task_id": "task-real", "status": "todo", "title": "real task", "parents": ["task-before"]}]
    assert state["gaps"][0]["title"] == "Connect office"
    assert state["trading_lab"]["labs"] == []
    assert state["reverse_engineering_lab"]["investigations"] == []
    assert state["policy"]["active"]["mode"] == "observe_only"
    assert state["privacy"]["telemetry"] == "disabled"
    assert state["activity_available"] is True


def test_office_keeps_missions_when_activity_ledger_is_unavailable(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    missions = MissionStore(tmp_path / "missions.db")
    missions.create(Mission(mission_id="mission-office", objective="Keep mission visible",
                            completion_criteria=["visible"]))
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: missions))
    def unavailable(*_args, **_kwargs):
        raise OSError("locked")

    monkeypatch.setattr(ExperienceLedger, "recent_tool_activity", unavailable)
    state = plugin_api.office_state()
    assert state["missions"][0]["mission_id"] == "mission-office"
    assert state["missions"][0]["worker_budget_usd"] is None
    assert state["activity"] == []
    assert state["activity_available"] is False
    assert state["tool_failures_available"] is False


def test_office_counts_persisted_failed_tool_completions_not_claims_or_unknown_effects(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    missions = MissionStore(tmp_path / "missions.db")
    ledger_path = tmp_path / "ledger.db"
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: missions))
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ExperienceLedger(ledger_path)))
    missions.create(Mission(mission_id="mission-failures", objective="Run a tool",
                            completion_criteria=["done"]))
    missions.request_task("mission-failures", "request", {"title": "one task"})
    missions.link_task("mission-failures", "request", "task-one", "active")
    for call_id, status in (("failed-one", "failed"), ("cancelled-one", "cancelled"), ("ok-one", "ok")):
        effect_hooks.pre_tool_call(tool_name="write_file", args={"path": "/tmp/secret.txt"},
                                   task_id="task-one", tool_call_id=call_id)
        effect_hooks.post_tool_call(tool_name="write_file", task_id="task-one",
                                    tool_call_id=call_id, result={"secret": "never-return"}, status=status)

    state = plugin_api.office_state()
    assert state["tool_failures_available"] is True
    assert state["tool_failures"]["count"] == 1
    assert len(state["tool_failures"]["recent"]) == 1
    assert state["tool_failures"]["recent"][0]["tool"] == "write_file"
    assert state["tool_failures"]["recent"][0]["task_id"] == "task-one"
    assert "secret" not in str(state["tool_failures"])
    assert ExperienceLedger(ledger_path).office_tool_failures(["mission-failures"])["count"] == 1
    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    response = client.get("/api/plugins/mission-control/state")
    assert response.status_code == 200, response.text
    assert response.json()["tool_failures"] == state["tool_failures"]


def test_office_ledger_projection_is_scoped_bounded_and_sanitized(tmp_path):
    ledger = ExperienceLedger(tmp_path / "profile-a" / "ledger.db")
    other = ExperienceLedger(tmp_path / "profile-b" / "ledger.db")
    for index in range(OFFICE_ACTIVITY_LIMIT + 5):
        ledger.record(kind="tool.completed", mission_id="mission-a", task_id="task-a",
                      tool="terminal", status="ok", payload={"secret": "never-return"},
                      event_id=f"event-{index:02d}")
    ledger.record(kind="tool.completed", mission_id="orphan", tool="terminal")
    ledger.record(kind="llm.completed", mission_id="mission-a", model="private-model")
    ledger.record(kind="tool.started", mission_id="mission-a", tool="secret/path?token=x",
                  status="untrusted", event_id="unsafe-tool")
    other.record(kind="tool.completed", mission_id="mission-a", tool="profile-b-only")

    result = ledger.recent_tool_activity(["mission-a"])
    assert len(result) == OFFICE_ACTIVITY_LIMIT
    assert all(item["mission_id"] == "mission-a" for item in result)
    assert all(item["tool"] != "profile-b-only" for item in result)
    assert all("payload" not in item and "session_id" not in item for item in result)
    assert result[0]["tool"] == "tool"
    assert result[0]["status"] == "unknown"


def test_office_projects_offline_reclaim_and_replacement_from_one_task(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    monkeypatch.setattr(web_server.app.state, "auth_required", False, raising=False)
    missions = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: missions))
    missions.create(Mission(mission_id="mission-office", objective="Recover one task",
                            completion_criteria=["done"]))
    missions.request_task("mission-office", "request", {"title": "one task"})
    missions.link_task("mission-office", "request", "task-one", "active")
    missions.transition("mission-office", MissionStatus.PLANNED)
    missions.transition("mission-office", MissionStatus.RUNNING)
    leases = WorkerLeaseService(missions)
    start = datetime.now(UTC) - timedelta(seconds=22)
    first = leases.claim("mission-office", "task-one", "worker-a", lease_id="lease-one",
                         ttl_seconds=5, now=start)

    offline = plugin_api.office_state(observed_at=start + timedelta(seconds=6))
    assert offline["summary"]["workers"] == 0
    assert offline["missions"][0]["workers"][0]["status"] == "active"
    assert offline["missions"][0]["workers"][0]["presence"] == "offline"
    assert leases.get("mission-office", first.lease_id).status is LeaseStatus.ACTIVE

    reclaimed = leases.claim("mission-office", "task-one", "worker-a", lease_id="lease-two",
                             ttl_seconds=5, now=start + timedelta(seconds=6))
    recovered = plugin_api.office_state(observed_at=start + timedelta(seconds=7))
    assert recovered["summary"]["workers"] == 1
    assert [item["presence"] for item in recovered["missions"][0]["workers"]] == ["offline", "active"]
    assert leases.get("mission-office", first.lease_id).status is LeaseStatus.EXPIRED

    replacement = leases.claim("mission-office", "task-one", "worker-b", lease_id="lease-three",
                               ttl_seconds=300, now=start + timedelta(seconds=12))
    assert leases.get("mission-office", reclaimed.lease_id).status is LeaseStatus.EXPIRED
    assert replacement.status is LeaseStatus.ACTIVE
    client = TestClient(web_server.app, raise_server_exceptions=False)
    url = "/api/plugins/mission-control/state"
    assert client.get(url).status_code == 401
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    response = client.get(url)
    assert response.status_code == 200, response.text
    workers = response.json()["missions"][0]["workers"]
    assert [(item["worker_id"], item["presence"]) for item in sorted(workers, key=lambda item: item["claimed_at"])] == [
        ("worker-a", "offline"), ("worker-a", "offline"), ("worker-b", "active")]
    assert response.json()["summary"]["workers"] == 1
    assert "heartbeat_at" not in response.text
    assert "expires_at" not in response.text
