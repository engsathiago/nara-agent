import json
import os
import sys
import time

import pytest

from evals.native_mouse.llm_gate import model_prompt, parse_plan, run_bounded_worker
from evals.native_mouse.run_gate import EXPECTED, TITLE, validate_owned_plan


def _capture():
    return {"width": 800, "height": 544, "elements": [
        {"index": 0, "role": "AXWindow", "label": TITLE, "bounds": [180, 530, 400, 272]},
        {"index": 1, "role": "AXTextField", "label": "fixture-input", "bounds": [209, 661, 342, 32]},
        {"index": 2, "role": "AXButton", "label": "Record", "bounds": [210, 720, 120, 34]},
        {"index": 99, "role": "AXWindow", "label": "Personal Notes", "bounds": [0, 0, 100, 100]},
    ]}


def test_model_plan_is_scoped_to_owned_field_button_and_phrase():
    capture = _capture()
    field, button = capture["elements"][1:3]
    good = [{"action": "click", "coordinate": [400, 294]},
            {"action": "type", "text": EXPECTED}, {"action": "click", "element": 2}]
    assert validate_owned_plan(good, capture, field, button) == good
    for mutated in (
        [{"action": "click", "coordinate": [1, 1]}, *good[1:]],
        [good[0], {"action": "type", "text": "private"}, good[2]],
        [*good[:2], {"action": "click", "element": 99}],
        [*good, {"action": "key", "keys": "ENTER"}],
        [{**good[0], "app": "Personal Notes"}, *good[1:]],
    ):
        with pytest.raises(ValueError):
            validate_owned_plan(mutated, capture, field, button)


def test_model_observation_omits_unrelated_app_and_plan_parser_is_strict():
    prompt = model_prompt(_capture())
    assert TITLE in prompt and "Record" in prompt and EXPECTED in prompt
    assert '"coordinate": [400, 294]' in prompt
    assert '"element": 2' in prompt
    assert "Personal Notes" not in prompt
    assert parse_plan(json.dumps({"actions": []})) == {"actions": []}
    with pytest.raises(ValueError):
        parse_plan(json.dumps({"actions": [], "other": "bad"}))


def test_model_worker_has_hard_deadline():
    started = time.monotonic()
    with pytest.raises(TimeoutError, match="hard deadline"):
        run_bounded_worker([sys.executable, "-c", "import time; time.sleep(10)"],
                           timeout_seconds=0.2, env=os.environ.copy())
    assert time.monotonic() - started < 3


def test_model_worker_checks_exit_status():
    with pytest.raises(RuntimeError, match="exited 7"):
        run_bounded_worker([sys.executable, "-c", "import sys; sys.exit(7)"],
                           timeout_seconds=2, env=os.environ.copy())
