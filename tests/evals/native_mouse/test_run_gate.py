import json

import pytest

from evals.native_mouse.run_gate import _field_coordinate, _observe_marker


def test_field_coordinate_maps_ax_desktop_to_retina_window_pixels():
    capture = {"width": 800, "height": 544, "elements": [
        {"role": "AXWindow", "label": "Nara Native Mouse Fixture", "bounds": [180, 530, 400, 272]},
    ]}
    field = {"bounds": [209, 661, 342, 32]}
    assert _field_coordinate(capture, field) == [400, 294]


def test_independent_marker_requires_exact_text_and_run_id(tmp_path):
    marker = tmp_path / "observed.json"
    with pytest.raises(ValueError, match="without an independent"):
        _observe_marker(marker, "expected")
    marker.write_text(json.dumps({"run_id": "other", "text": "nara-mouse-fixture-OK"}))
    with pytest.raises(ValueError, match="unexpected"):
        _observe_marker(marker, "expected")
    marker.write_text(json.dumps({"run_id": "expected", "text": "nara-mouse-fixture-OK"}))
    assert _observe_marker(marker, "expected")["run_id"] == "expected"


@pytest.mark.platforms("macos")
def test_mac_ax_capture_provides_exact_window_local_pixel_fallback():
    from tools.computer_use import tool
    from tools.computer_use.backend import CaptureResult, UIElement

    cap = CaptureResult(mode="ax", width=800, height=544,
                        app="nara-native-mouse-fixture", window_title="Nara Native Mouse Fixture",
                        elements=[
                            UIElement(index=0, role="AXWindow", label="Nara Native Mouse Fixture",
                                      bounds=(180, 530, 400, 272), app=""),
                            UIElement(index=1, role="AXTextField", label="fixture-input",
                                      bounds=(209, 661, 342, 32), app=""),
                        ])
    out = json.loads(tool._capture_response(cap))
    assert out["elements"][1]["coordinate_fallback"] == [400, 294]
    assert "window-local" in out["summary"]
    assert "bounds_scale" not in out
    cap.height = 200  # screenshot cannot be mapped safely to this window
    out = json.loads(tool._capture_response(cap))
    assert "coordinate_fallback" not in out["elements"][1]
