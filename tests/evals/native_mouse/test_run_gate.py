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
