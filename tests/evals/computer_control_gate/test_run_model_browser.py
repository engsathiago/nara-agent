"""The live model gate must use the independent server effect as its oracle."""

from evals.computer_control_gate.run_model_browser import _passed, _tool_names


def test_model_claim_cannot_replace_one_browser_effect():
    answer = {"completed": True, "final_response": "I clicked Confirmar"}
    browser = ["browser_exec"]

    assert not _passed(answer, browser, 0)
    assert not _passed(answer, browser, 2)
    assert not _passed(answer, ["terminal", "browser_exec"], 1)
    assert not _passed({"completed": False}, browser, 1)
    assert _passed(answer, browser, 1)


def test_tool_names_come_from_model_messages():
    messages = [
        {"role": "user", "content": "Open the page"},
        {"role": "assistant", "tool_calls": [
            {"function": {"name": "browser_exec", "arguments": "{}"}},
        ]},
        {"role": "tool", "name": "browser_exec", "content": "ok"},
    ]
    assert _tool_names(messages) == ["browser_exec"]
