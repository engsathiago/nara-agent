from __future__ import annotations

from plugins.mission_control import voice_bridge
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore


def test_wake_reuses_active_text_mission_and_transcript_is_receipted(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(
        mission_id="mission-1", objective="build", completion_criteria=["built"],
        session_id="session-1",
    ))
    store.bind_goal("mission-1", {
        "session_id": "session-1", "goal": "build", "authority": "mission_control",
    })
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))

    decision = voice_bridge.on_voice_wake(
        session_id="session-1", request_id="wake-1", phrase="Ei, Nara")
    voice_bridge.on_voice_transcript(
        session_id="session-1", request_id="utterance-1", transcript="continue o projeto")

    mission = store.get("mission-1")
    assert decision["reuse_session"] is True
    assert [event["presence"] for event in mission.voice_events.values()] == ["listening", "thinking"]
    transcript_event = list(mission.voice_events.values())[1]
    assert "transcript" not in transcript_event
    assert transcript_event["transcript_chars"] == len("continue o projeto")
    assert transcript_event["intent"] == "request"


def test_barge_in_correction_cancel_and_reconnect_are_distinct(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(
        mission_id="mission-voice", objective="voice task", completion_criteria=["done"]))
    store.bind_goal("mission-voice", {"session_id": "session-voice"})
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))

    voice_bridge.on_voice_transcript(
        session_id="session-voice", transcript="na verdade use o arquivo B",
        surface="cli", barge_in=True, request_id="correction")
    reconnect = voice_bridge.record_presence(
        "session-voice", voice_bridge.PresenceState.RECONNECTING,
        provider="webrtc", request_id="reconnect")

    mission = store.get("mission-voice")
    events = list(mission.voice_events.values())
    assert events[0]["intent"] == "correction"
    assert reconnect["presence"] == "reconnecting"
    assert voice_bridge.classify_voice_intent("pare", barge_in=True).value == "cancel_speech"
    assert voice_bridge.classify_voice_intent(
        "cancele a missão", barge_in=True).value == "cancel_mission"
    assert store.get("mission-voice").status.value == "draft"


def test_reconnect_prefers_active_mission_over_recent_terminal_history(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(
        mission_id="old", objective="finished task", completion_criteria=["done"]))
    store.bind_goal("old", {"session_id": "shared-session"})
    store.transition("old", MissionStatus.CANCELLED)
    store.create(Mission(
        mission_id="active", objective="current task", completion_criteria=["done"]))
    store.bind_goal("active", {"session_id": "shared-session"})
    store.record_voice_event("old", {"voice_event_id": "late-old", "presence": "reconnecting"},
                             idempotency_key="late-old")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))

    decision = voice_bridge.on_voice_wake(
        session_id="shared-session", request_id="wake-after-reconnect")
    voice_bridge.on_voice_transcript(
        session_id="shared-session", transcript="continue o trabalho atual",
        request_id="turn-after-reconnect")
    presence = voice_bridge.record_presence(
        "shared-session", voice_bridge.PresenceState.FOLLOWUP,
        request_id="presence-after-reconnect")

    assert decision["reuse_session"] is True
    assert decision["mission_id"] == "active"
    assert presence["mission_id"] == "active"
    assert len(store.get("active").voice_events) == 3
    assert len(store.get("old").voice_events) == 1


def test_wake_replay_retains_first_timestamp_and_current_mission_status(tmp_path, monkeypatch):
    from plugins.mission_control.store import IdempotencyConflictError
    import pytest

    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="wake", objective="build", completion_criteria=["done"]))
    store.bind_goal("wake", {"session_id": "session"})
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    voice_bridge.on_voice_wake(session_id="session", request_id="same")
    original = store.get("wake").voice_events
    store.transition("wake", MissionStatus.CANCELLED)
    replay = voice_bridge.on_voice_wake(session_id="session", request_id="same")
    assert replay["reuse_session"] is False
    assert store.get("wake").voice_events == original
    with pytest.raises(IdempotencyConflictError):
        voice_bridge.on_voice_wake(session_id="session", request_id="same", phrase="changed")


def test_wake_record_race_accepts_only_matching_committed_payload(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="race", objective="build", completion_criteria=["done"]))
    store.bind_goal("race", {"session_id": "session"})
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    record = store.record_voice_event

    def competing_record(mission_id, payload, *, idempotency_key):
        record(mission_id, {**payload, "observed_at": "2026-11-30T00:00:00+00:00"},
               idempotency_key=idempotency_key)
        return record(mission_id, payload, idempotency_key=idempotency_key)

    monkeypatch.setattr(store, "record_voice_event", competing_record)
    decision = voice_bridge.on_voice_wake(session_id="session", request_id="raced")
    assert decision["reuse_session"] is True
    assert len(store.get("race").voice_events) == 1
