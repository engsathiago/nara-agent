"""Speaker lifecycle contracts without an audio device or external model."""

import json
import queue
import sys
import threading
from unittest.mock import MagicMock, patch


def _queue(*deltas):
    pending = queue.Queue()
    for delta in (*deltas, None):
        pending.put(delta)
    return pending


def test_sync_playback_reports_start_once_and_end_after_audio(monkeypatch):
    """Presence follows the actual output boundary, not sentence generation."""
    from tools import tts_tool
    from tools.tts_tool_speaker import stream_tts_to_speaker

    events = []

    def fake_synth(text, output_path):
        with open(output_path, "wb") as artifact:
            artifact.write(b"audio")
        return json.dumps({"success": True, "file_path": output_path})

    fake_vm = MagicMock()
    fake_vm.play_audio_file.side_effect = lambda _path: events.append("play")
    monkeypatch.setattr(tts_tool, "text_to_speech_tool", fake_synth)
    monkeypatch.setitem(sys.modules, "tools.voice_mode", fake_vm)

    done = threading.Event()
    with patch("tools.tts_streaming.resolve_streaming_provider", return_value=None):
        stream_tts_to_speaker(
            _queue("Hello there. ", "Another sentence. "), threading.Event(), done,
            on_playback_start=lambda: events.append("start"),
            on_playback_end=lambda: events.append("end"),
        )
    assert events == ["start", "play", "end"]
    assert done.is_set()


def test_no_audio_does_not_report_speaking(monkeypatch):
    from tools.tts_tool_speaker import stream_tts_to_speaker

    events = []
    with patch("tools.tts_streaming.resolve_streaming_provider", return_value=None):
        stream_tts_to_speaker(
            _queue(), threading.Event(), threading.Event(),
            on_playback_start=lambda: events.append("start"),
            on_playback_end=lambda: events.append("end"),
        )
    assert events == []


def test_cancelled_tempfile_stream_never_restarts_output(monkeypatch):
    """A barge can arrive after PCM is buffered but before the player starts."""
    from tools.tts_tool_speaker import _play_via_tempfile

    stop = threading.Event()
    events = []
    fake_vm = MagicMock()
    fake_vm.play_audio_file.side_effect = lambda _path: events.append("play")
    monkeypatch.setitem(sys.modules, "tools.voice_mode", fake_vm)

    def chunks():
        yield b"\0\0" * 100
        stop.set()
        yield b"\0\0" * 100

    _play_via_tempfile(chunks(), stop, on_playback_start=lambda: events.append("start"))

    assert events == []
