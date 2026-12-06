"""Model fallback is attributable to the mission without retaining request secrets."""

from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger, record_model_fallback
from plugins.mission_control.store import MissionStore


def test_model_fallback_receipt_survives_replay_and_restart(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    missions = MissionStore.open_default()
    missions.create(Mission(mission_id="route-mission", objective="write file",
                            completion_criteria=["file verified"], session_id="route-session"))
    missions.request_task("route-mission", "deliver", {"title": "deliver"})
    missions.link_task("route-mission", "deliver", "route-task", "running")
    event = dict(session_id="route-session", task_id="route-task", turn_id="route-turn",
                 api_request_id="failed-wire-1", from_model="primary", from_provider="custom",
                 to_model="secondary", to_provider="custom", reason="auth")

    record_model_fallback(**event)
    record_model_fallback(**event)
    rows = ExperienceLedger.open_default().events("route-mission")
    assert len(rows) == 1
    row = rows[0]
    assert row["kind"] == "llm.route.changed"
    assert (row["task_id"], row["turn_id"], row["model"], row["provider"]) == (
        "route-task", "route-turn", "secondary", "custom")
    assert row["payload"] == {
        "from_model": "primary", "from_provider": "custom",
        "to_model": "secondary", "to_provider": "custom",
        "reason": "auth", "failed_api_request_id": "failed-wire-1",
    }
    assert ExperienceLedger.open_default().events("route-mission") == rows
