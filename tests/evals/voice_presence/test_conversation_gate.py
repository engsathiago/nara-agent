"""The local voice gate requires playback states in the durable mission ledger."""

import pytest

from evals.voice_presence.run_conversation_gate import _verify_speech_presence
from plugins.mission_control.voice_bridge import _event_id


@pytest.fixture
def speech_presence():
    hooks = [dict(session_id="session", request_id="speech", presence=state)
             for state in ("speaking", "followup")]
    events = [dict(kind="presence", presence=hook["presence"], session_id="session",
                   voice_event_id=_event_id(f"presence:{hook['presence']}", "session", "speech"))
              for hook in hooks]
    return hooks, events


def test_speech_presence_accepts_ordered_states_for_one_request(speech_presence):
    hooks, events = speech_presence
    _verify_speech_presence("session", hooks, events)


@pytest.mark.parametrize("failure", ["missing", "out_of_order", "wrong_request", "wrong_session"])
def test_speech_presence_rejects_incomplete_or_uncorrelated_hooks(speech_presence, failure):
    hooks, events = speech_presence
    if failure == "missing":
        hooks.pop()
    elif failure == "out_of_order":
        hooks.reverse()
    elif failure == "wrong_request":
        hooks[1]["request_id"] = "other"
    else:
        hooks[1]["session_id"] = "other"
    with pytest.raises(RuntimeError, match="speaking followed by followup|changed session or request"):
        _verify_speech_presence("session", hooks, events)


@pytest.mark.parametrize("failure", ["missing", "out_of_order", "wrong_identity"])
def test_speech_presence_rejects_incomplete_or_uncorrelated_ledger(speech_presence, failure):
    hooks, events = speech_presence
    if failure == "missing":
        events.pop()
    elif failure == "out_of_order":
        events.reverse()
    else:
        events[1]["voice_event_id"] = _event_id("presence:followup", "session", "other")
    with pytest.raises(RuntimeError, match="mission did not persist ordered speech presence"):
        _verify_speech_presence("session", hooks, events)
