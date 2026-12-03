"""An empty driver frame must not appear to the model as a usable capture."""

import json

from tools.computer_use import tool
from tools.computer_use.backend import CaptureResult
from tools.computer_use.cua_backend_capture import _CaptureMixin


class EmptyCapture(_CaptureMixin):
    def __init__(self):
        self._active_pid, self._active_window_id = None, None
        self._last_app = ""
        self._session_id = "fixture"

    def _resolve_capture_windows(self, *_):
        return [{"pid": 42, "window_id": 12, "app_name": "Example", "off_screen": False, "z_index": 1}]

    def _set_active_target(self, target):
        self._active_pid, self._active_window_id = target["pid"], target["window_id"]

    def _clear_active_target(self):
        self._active_pid, self._active_window_id = None, None

    def _capture_window_state(self):
        return None, None, [], ""


def test_empty_driver_frame_disarms_target_and_returns_explicit_failure():
    backend = EmptyCapture()
    captured = backend.capture("ax", pid=42, window_id=12)
    response = json.loads(tool._capture_response(captured))
    assert response["code"] == "capture_unavailable"
    assert "list_windows" in response["error"]
    assert backend._active_pid is backend._active_window_id is None


def test_empty_noop_frame_does_not_look_like_successful_observation():
    response = json.loads(tool._capture_response(CaptureResult(mode="vision", width=0, height=0)))
    assert response["code"] == "capture_unavailable"


def test_screenshot_only_ax_frame_disarms_target_instead_of_appearing_observed():
    class ScreenshotOnly(EmptyCapture):
        def _capture_window_state(self):
            return "aGVsbG8=", "image/png", [], "Example"

    backend = ScreenshotOnly()
    captured = backend.capture("ax", pid=42, window_id=12)
    response = json.loads(tool._capture_response(captured))
    assert response["code"] == "capture_unavailable"
    assert "Accessibility tree unavailable" in response["error"]
    assert backend._active_pid is backend._active_window_id is None


def test_screenshot_only_som_frame_can_still_be_used_for_pixels():
    class ScreenshotOnly(EmptyCapture):
        def _capture_window_state(self):
            return "aGVsbG8=", "image/png", [], "Example"

    backend = ScreenshotOnly()
    captured = backend.capture("som", pid=42, window_id=12)
    assert captured.png_b64 == "aGVsbG8="
    assert backend._active_pid == 42
    assert backend._active_window_id == 12
