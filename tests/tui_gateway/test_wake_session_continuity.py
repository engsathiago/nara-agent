"""Native wake event -> lifecycle decision -> durable mission; no acoustic detector claim."""
from types import SimpleNamespace

import pytest

from nara_cli import lifecycle
from plugins.mission_control.contracts import Mission, MissionStatus
from plugins.mission_control.store import MissionStore
from plugins.mission_control.voice_bridge import on_voice_wake
from tools import wake_word
from tui_gateway import server


def _resolve(sid, request_id="wake-1", new=True):
    return server.handle_request({"id": "resolve", "method": "wake.resolve", "params": {
        "session_id": sid, "request_id": request_id, "phrase": "Ei, Nara",
        "surface": "gui", "start_new_session": new,
    }})


@pytest.fixture
def mission(tmp_path, monkeypatch):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="active", objective="build", completion_criteria=["done"]))
    store.bind_goal("active", {"session_id": "current-session"})
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(lifecycle, "_plugin_hooks", lambda name, **kw: [on_voice_wake(**kw)])
    return store


def test_detected_event_resolves_current_session_and_replay_records_once(mission, monkeypatch):
    events = []
    owner = SimpleNamespace(_closed=False)
    monkeypatch.setattr(wake_word, "pause_listening", lambda **kw: True)
    monkeypatch.setattr(wake_word, "owns_listener", lambda owner: True)
    monkeypatch.setattr(wake_word, "get_last_match", lambda: None)
    monkeypatch.setattr(server, "_emit", lambda name, sid, payload: events.append(payload))
    server._wake_detect_handler(owner, "old-armed-session", "Ei, Nara", True)()
    event = events[0]
    first = _resolve("current-session", event["request_id"])
    replay = _resolve("current-session", event["request_id"])
    assert first["result"] == replay["result"] == {"reuse_session": True, "start_new_session": False}
    assert len(mission.get("active").voice_events) == 1
    assert mission.get("active").goal_ref["session_id"] == "current-session"
    assert _resolve("no-mission")["result"]["start_new_session"] is True
    assert _resolve("no-mission", new=False)["result"]["start_new_session"] is False
    mission.transition("active", MissionStatus.CANCELLED)
    assert _resolve("current-session", "next-wake")["result"]["start_new_session"] is True


def test_legacy_runtime_identity_uses_its_agent_conversation(mission, monkeypatch):
    monkeypatch.setitem(server._sessions, "runtime-id", {
        "agent": SimpleNamespace(session_id="current-session"), "profile_home": None})
    assert _resolve("runtime-id")["result"]["reuse_session"] is True
    assert len(mission.get("active").voice_events) == 1


def test_resolver_uses_requested_profile_store_without_cross_profile_receipt(tmp_path, monkeypatch):
    monkeypatch.setattr(lifecycle, "_plugin_hooks", lambda name, **kw: [on_voice_wake(**kw)])
    homes = {name: tmp_path / name for name in ("work", "personal")}
    stores = {}
    for name, home in homes.items():
        home.mkdir()
        with server._session_profile_runtime_scope({"profile_home": str(home)}):
            store = MissionStore.open_default()
            store.create(Mission(mission_id=name, objective="build", completion_criteria=["done"]))
            store.bind_goal(name, {"session_id": "same-session"})
            if name == "personal":
                store.transition(name, MissionStatus.CANCELLED)
            stores[name] = store
    monkeypatch.setattr(server, "_profile_home", lambda name: homes[name])
    result = server.handle_request({"id": "profile", "method": "wake.resolve", "params": {
        "profile": "work", "session_id": "same-session", "request_id": "wake-profile", "surface": "gui",
    }})
    assert result["result"]["reuse_session"] is True
    assert len(stores["work"].get("work").voice_events) == 1
    assert stores["personal"].get("personal").voice_events == {}
