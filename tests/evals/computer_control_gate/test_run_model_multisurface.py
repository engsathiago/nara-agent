"""A deferred computer_use call counts only with an independently observed effect."""

import json

from evals.computer_control_gate.run_model_multisurface import _calls, _observed


def test_deferred_computer_use_calls_are_normalized():
    messages = [
        {"role": "assistant", "tool_calls": [{"function": {
            "name": "terminal", "arguments": json.dumps({"command": "shasum page.html"}),
        }}]},
        {"role": "assistant", "tool_calls": [{"function": {
            "name": "tool_call", "arguments": json.dumps({"calls": [
                {"name": "computer_use", "arguments": {"action": "click", "element": 1}},
            ]}),
        }}]},
    ]
    assert _calls(messages) == [
        {"name": "terminal", "arguments": {"command": "shasum page.html"}},
        {"name": "computer_use", "arguments": {"action": "click", "element": 1}},
    ]


def test_multisurface_oracle_requires_one_post_and_native_marker(tmp_path):
    marker = tmp_path / "clicked"
    calls = [
        {"name": "terminal", "arguments": {"command": "shasum page.html"}},
        {"name": "browser_exec", "arguments": {"code": "click"}},
        {"name": "computer_use", "arguments": {
            "action": "capture", "pid": 42, "window_id": 7}},
        {"name": "computer_use", "arguments": {"action": "click", "element": 1}},
    ]
    messages = [
        {"role": "tool", "tool_name": "terminal", "content": "expected-sha  page.html"},
        {"role": "tool", "tool_name": "browser_exec", "content": "nara-owned-commit:1"},
    ]
    assert not all(_observed(calls, messages, "expected-sha", 1, marker, 42, 7, 1).values())
    marker.write_text("clicked\n", encoding="utf-8")
    assert all(_observed(calls, messages, "expected-sha", 1, marker, 42, 7, 1).values())
    assert not all(_observed(calls, messages, "expected-sha", 2, marker, 42, 7, 1).values())
