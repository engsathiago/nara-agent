import pytest

from evals.native_mouse import real_textedit_gate as gate


def test_owned_textedit_edit_stops_before_input_if_capture_title_differs(monkeypatch):
    window = {"title": "owned.txt", "pid": 42, "window_id": 19}

    def capture_only(args):
        assert args == {"action": "capture", "mode": "ax", "pid": 42, "window_id": 19}
        return {
            "width": 100,
            "window_title": "other.txt",
            "elements": [{"index": 3, "role": "AXTextArea", "label": gate.INITIAL}],
        }

    observations = []
    monkeypatch.setattr(gate, "_call", capture_only)
    with pytest.raises(ValueError, match="did not identify the owned document"):
        gate._edit(window, observations)
    assert observations == []
