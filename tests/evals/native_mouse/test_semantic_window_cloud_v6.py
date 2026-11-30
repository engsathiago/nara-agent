"""Read-only retries must not turn a stale AX tree into input on another window."""

from types import SimpleNamespace

import pytest

from evals.native_mouse import semantic_window_cloud_v6 as gate


def _target():
    return {"child": SimpleNamespace(pid=321), "title": "Nara Report Fixture",
            "button": "Record", "window_id": 777}


def _capture():
    return {"width": 800, "height": 600, "elements": [
        {"role": "AXWindow", "label": "Nara Report Fixture", "bounds": [0, 0, 400, 300]},
        {"role": "AXTextField", "label": "fixture-input", "bounds": [30, 40, 200, 30]},
        {"role": "AXButton", "label": "Record", "index": 2, "bounds": [30, 90, 80, 30]},
    ]}


def test_transient_empty_ax_rebinds_only_exact_owned_window(monkeypatch):
    calls = []
    captures = iter(({"elements": []}, _capture()))

    def call(args):
        calls.append(args)
        if args["action"] == "list_windows":
            return {"windows": [
                {"pid": 999, "title": "Nara Draft Fixture", "window_id": 778},
                {"pid": 321, "title": "Nara Report Fixture", "window_id": 779,
                 "off_screen": False},
            ]}
        if args["action"] == "capture":
            assert args["pid"] == 321 and args["window_id"] == 779
            return next(captures)
        raise AssertionError("input attempted during read-only recovery")

    monkeypatch.setattr(gate.owned, "_call", call)
    monkeypatch.setattr(gate.time, "sleep", lambda _: None)
    target = _target()
    assert gate.stable_owned_capture(target) == _capture()
    assert target["window_id"] == 779
    assert [c["action"] for c in calls] == ["list_windows", "capture", "list_windows", "capture"]


def test_wrong_pid_never_captures_or_inputs(monkeypatch):
    calls = []

    def call(args):
        calls.append(args)
        assert args["action"] == "list_windows"
        return {"windows": [{"pid": 999, "title": "Nara Report Fixture",
                             "window_id": 779, "off_screen": False}]}

    monkeypatch.setattr(gate.owned, "_call", call)
    monkeypatch.setattr(gate.time, "sleep", lambda _: None)
    with pytest.raises(ValueError, match="after 3 read-only attempts"):
        gate.stable_owned_capture(_target())
    assert len(calls) == 3


def test_ambiguous_owned_window_fails_without_capture(monkeypatch):
    calls = []

    def call(args):
        calls.append(args)
        assert args["action"] == "list_windows"
        return {"windows": [{"pid": 321, "title": "Nara Report Fixture", "window_id": i}
                            for i in (779, 780)]}

    monkeypatch.setattr(gate.owned, "_call", call)
    with pytest.raises(ValueError, match="ambiguous"):
        gate.stable_owned_capture(_target())
    assert len(calls) == 1
