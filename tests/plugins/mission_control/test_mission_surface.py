"""Mission resume through the public plugin registry and atomic mission claims."""

from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore, MissionStoreError


def test_goal_claim_has_one_winner_across_concurrent_sessions(tmp_path):
    for index in range(8):
        store = MissionStore(tmp_path / f"concurrent-{index}.db")
        mission_id = f"claim-{index}"
        store.create(Mission(mission_id=mission_id, objective="Build report",
                             completion_criteria=["report exists"]))
        barrier = Barrier(2)

        def claim(session_id):
            barrier.wait()
            try:
                return store.bind_goal(mission_id, {"session_id": session_id}).goal_ref["session_id"]
            except MissionStoreError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(claim, "session-a")
            second = pool.submit(claim, "session-b")
            results = [first.result(), second.result()]

        assert sorted(result for result in results if result) in (["session-a"], ["session-b"])
        winner = store.get(mission_id).goal_ref["session_id"]
        assert winner in {"session-a", "session-b"}
        assert [event.event_type for event in store.events(mission_id)].count("mission.goal_bound") == 1
        assert store.verify_projection(mission_id)
        assert store.bind_goal(mission_id, {"session_id": winner}).goal_ref["session_id"] == winner
        assert [event.event_type for event in store.events(mission_id)].count("mission.goal_bound") == 1


def test_session_claim_has_one_active_mission_across_concurrent_missions(tmp_path):
    for index in range(8):
        store = MissionStore(tmp_path / f"same-session-{index}.db")
        mission_ids = (f"first-{index}", f"second-{index}")
        for mission_id in mission_ids:
            store.create(Mission(mission_id=mission_id, objective="Build report",
                                 completion_criteria=["report exists"]))
        barrier = Barrier(2)

        def claim(mission_id):
            barrier.wait()
            try:
                store.bind_goal(mission_id, {"session_id": "shared-session"})
                return mission_id
            except MissionStoreError:
                return None

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(claim, mission_ids[0])
            second = pool.submit(claim, mission_ids[1])
            winners = [mission_id for mission_id in (first.result(), second.result()) if mission_id]

        assert len(winners) == 1
        assert [mission_id for mission_id in mission_ids
                if store.get(mission_id).goal_ref.get("session_id") == "shared-session"] == winners
        assert sum(event.event_type == "mission.goal_bound"
                   for mission_id in mission_ids for event in store.events(mission_id)) == 1
        store.transition(winners[0], MissionStatus.CANCELLED)
        next_mission = next(mission_id for mission_id in mission_ids if mission_id != winners[0])
        assert store.bind_goal(next_mission, {"session_id": "shared-session"}).goal_ref[
            "session_id"] == "shared-session"


def test_runtime_registry_resume_binds_only_calling_session(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    from nara_cli.plugins import discover_plugins
    from nara_cli.goals import load_goal
    from model_tools import get_tool_definitions
    from tools.registry import registry

    discover_plugins()
    assert registry.get_entry("nara_mission_resume") is not None
    assert "nara_mission_resume" in {
        definition["function"]["name"]
        for definition in get_tool_definitions(
            enabled_toolsets=["mission_control"], skip_tool_search_assembly=True)
    }
    store = MissionStore.open_default()
    store.create(Mission(mission_id="gateway-mission", objective="Build report",
                         completion_criteria=["report exists"]))

    first = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission", "session_id": "spoofed"},
        session_id="real-session"))
    assert first["status"] == "running"
    assert first["session_id"] == "real-session"
    assert store.get("gateway-mission").goal_ref["session_id"] == "real-session"
    assert load_goal("real-session").goal == "Build report"

    repeated = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission"}, session_id="real-session"))
    assert repeated["status"] == "running"
    assert repeated["event_count"] == first["event_count"]

    other = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "gateway-mission"}, session_id="other-session"))
    assert other["status"] == "refused"
    assert store.get("gateway-mission").goal_ref["session_id"] == "real-session"
    assert load_goal("other-session") is None
    store.create(Mission(mission_id="other-mission", objective="Build report",
                         completion_criteria=["report exists"]))
    same_session = json.loads(registry.dispatch(
        "nara_mission_resume", {"mission_id": "other-mission"}, session_id="real-session"))
    assert same_session["status"] == "refused"
    assert "gateway-mission" in same_session["reason"]
    assert store.get("other-mission").goal_ref == {}
    assert load_goal("real-session").goal == "Build report"
    assert [event.event_type for event in store.events("gateway-mission")] == [
        "mission.created", "mission.goal_bound", "mission.status_changed", "mission.status_changed",
    ]
