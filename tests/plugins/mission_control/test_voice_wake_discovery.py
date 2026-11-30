"""The installed Mission Control hook must reach the real gateway wake route."""

from nara_cli import plugins
from plugins.mission_control.contracts import Mission
from plugins.mission_control.store import MissionStore
from tui_gateway import server


def test_discovered_voice_hook_keeps_the_current_mission(tmp_path, monkeypatch):
    home = tmp_path / "nara-home"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    plugins._reset_plugin_managers_for_tests()
    try:
        plugins.discover_plugins(force=True)
        store = MissionStore.open_default()
        store.create(Mission(
            mission_id="voice-discovery", objective="Continue by voice",
            completion_criteria=["done"],
        ))
        store.bind_goal("voice-discovery", {"session_id": "foreground"})

        request = {"id": "wake", "method": "wake.resolve", "params": {
            "session_id": "foreground", "request_id": "wake-discovery-1",
            "phrase": "Ei, Nara", "surface": "gui", "start_new_session": True,
        }}
        first = server.handle_request(request)
        replay = server.handle_request(request)

        assert first["result"] == replay["result"] == {
            "reuse_session": True, "start_new_session": False,
        }
        assert len(store.get("voice-discovery").voice_events) == 1
    finally:
        plugins._reset_plugin_managers_for_tests()
