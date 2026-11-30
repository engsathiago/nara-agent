import json

import pytest

from evals.native_mouse.semantic_window_gate import (
    model_prompt, parse_selection, selection_observation, validate_selection,
)
from evals.native_mouse.two_window_gate import DECOY_TITLE, TARGET_TITLE


def _row(title, button, window_id, field_x):
    return {"title": title, "button": button, "window_id": window_id,
            "capture": {"width": 800, "height": 544, "elements": [
                {"index": 0, "role": "AXWindow", "label": title,
                 "bounds": [180, 530, 400, 272]},
                {"index": 1, "role": "AXTextField", "label": "fixture-input",
                 "bounds": [field_x, 661, 300, 32]},
                {"index": 2, "role": "AXButton", "label": button,
                 "bounds": [field_x, 712, 122, 36]},
                {"index": 99, "role": "AXWindow", "label": "Personal Notes",
                 "bounds": [0, 0, 100, 100]},
            ]}}


def test_selector_sees_only_semantic_owned_window_ids():
    observation = selection_observation([
        _row(DECOY_TITLE, "Archive", 10, 210),
        _row(TARGET_TITLE, "Record", 20, 250),
    ])
    prompt = model_prompt(observation)
    assert "Personal Notes" not in prompt
    assert "field_coordinate" not in prompt and "button_element" not in prompt
    assert [row["window_id"] for row in observation["windows"]] == [10, 20]
    assert parse_selection(json.dumps({"window_id": 20})) == 20
    assert validate_selection({"window_id": 20, "receipt": {"source": "nara_AIAgent"}}, 20) == {
        "source": "nara_AIAgent"}
    assert validate_selection({"window_id": 20, "receipt": {"source": "deterministic_preflight"}},
                              20, expected_source="deterministic_preflight") == {
        "source": "deterministic_preflight"}


def test_selector_rejects_decoy_and_extra_output():
    for answer in ('{"window_id": 10, "actions": []}', '{"window_id": "20"}'):
        with pytest.raises(ValueError):
            parse_selection(answer)
    with pytest.raises(ValueError, match="wrong owned window"):
        validate_selection({"window_id": 10, "receipt": {"source": "nara_AIAgent"}}, 20)
