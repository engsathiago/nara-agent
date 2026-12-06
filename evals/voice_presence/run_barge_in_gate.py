"""Opt-in synthetic CLI barge-in: STT -> local LLM -> streaming TTS -> correction.

The microphone and speakers are replaced at their device seams. Real generated WAVs
still pass through configured STT, and the LLM/TTS paths are production code. Run with
a fresh disposable NARA_HOME and local Ollama qwen3.5:4b. This does not test acoustic
wake detection, real microphone separation, or speaker latency.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
import uuid
from pathlib import Path

from evals.voice_presence.run_conversation_gate import _RecordedTake, _audio_summary, _sha256


def _say_wav(output: Path, name: str, words: str) -> Path:
    aiff, wav = output / f"{name}.aiff", output / f"{name}.wav"
    subprocess.run(["say", "-v", "Luciana", "-o", str(aiff), words], check=True, timeout=30)
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                   check=True, timeout=30)
    aiff.unlink()
    return wav


def run(output: Path, profile: Path | None = None) -> dict:
    output = output.resolve()
    source_root = Path(__file__).resolve().parents[2]
    profile = profile.resolve() if profile else output / "profile"
    if source_root == output or source_root in output.parents:
        raise ValueError("choose an output directory outside the source checkout")
    if profile == (Path.home() / ".nara").resolve() or source_root == profile or source_root in profile.parents:
        raise ValueError("choose a disposable NARA_HOME outside the checkout")
    if Path(os.environ.get("NARA_HOME", "")).resolve() != profile:
        raise ValueError(f"set NARA_HOME={profile} before launching scripts/nara-python")
    if (output / "result.json").exists():
        raise ValueError("choose an output directory without an existing result")
    if not all(shutil.which(command) for command in ("say", "ffmpeg")):
        raise RuntimeError("macOS say and ffmpeg are required")
    output.mkdir(parents=True, exist_ok=True)
    profile.mkdir(parents=True, exist_ok=True)
    profile.joinpath("config.yaml").write_text(
        "model:\n  default: qwen3.5:4b\n  provider: custom\n"
        "  base_url: http://127.0.0.1:11434/v1\n"
        "stt:\n  provider: local\n  local:\n    model: tiny\n    language: pt\n"
        "tts:\n  provider: macos-say\n  providers:\n    macos-say:\n"
        "      type: command\n      output_format: wav\n"
        "      command: \"say -v Luciana -o {output_path}.aiff -f {input_path} "
        "&& ffmpeg -nostdin -y -loglevel error -i {output_path}.aiff "
        "-ar 16000 -ac 1 -c:a pcm_s16le {output_path}\"\n",
        encoding="utf-8",
    )
    first_wav = _say_wav(output, "first", "Nara, diga três frases curtas sobre a cor azul.")
    correction_wav = _say_wav(output, "correction", "Na verdade, fale só sobre a cor verde.")
    first_sha, correction_sha = _sha256(first_wav), _sha256(correction_wav)

    from cli import NaraCLI
    from nara_cli import cli_voice_mixin
    from plugins.mission_control.contracts import Mission
    from plugins.mission_control.store import MissionStore
    from tools import voice_mode

    hooks: list[dict] = []
    playback: list[dict] = []
    first_started = threading.Event()
    first_cut = threading.Event()
    triggered = threading.Event()
    old_hook = cli_voice_mixin._emit_voice_hook
    old_listen, old_play, old_stop = (
        voice_mode.full_duplex_listen, voice_mode.play_audio_file, voice_mode.stop_playback)

    def observe_hook(event: str, **payload):
        result = old_hook(event, **payload)
        if event in {"voice_presence", "voice_transcript"}:
            hooks.append({"event": event, **payload})
        return result

    def synthetic_listener(should_stop, *, on_trigger, **_kwargs):
        if triggered.is_set():
            return None
        if not first_started.wait(45):
            return None
        triggered.set()
        on_trigger("playback")
        return str(correction_wav)

    def silent_player(path):
        summary = _audio_summary(path)
        summary["turn"] = "first" if not triggered.is_set() else "correction"
        playback.append(summary)
        if len(playback) == 1:
            first_started.set()
            return first_cut.wait(30)
        return True

    def silent_stop():
        first_cut.set()

    cli_voice_mixin._emit_voice_hook = observe_hook
    voice_mode.full_duplex_listen = synthetic_listener
    voice_mode.play_audio_file = silent_player
    voice_mode.stop_playback = silent_stop
    try:
        cli = NaraCLI(model="qwen3.5:4b", provider="custom", api_key="ollama",
                      base_url="http://127.0.0.1:11434/v1", toolsets=[], max_turns=2,
                      run_budget=90, ignore_rules=True)
        if not cli._init_agent():
            raise RuntimeError("local model session could not initialize")
        sid = cli.session_id
        store = MissionStore.open_default()
        mission_id = f"voice-barge-{uuid.uuid4().hex[:12]}"
        store.create(Mission(mission_id=mission_id, objective="conversar por voz",
                             completion_criteria=["resposta à correção"], session_id=sid))
        store.bind_goal(mission_id, {"session_id": sid, "authority": "mission_control"})
        cli_voice_mixin._emit_voice_hook("voice_wake_detected", session_id=sid,
                                         surface="cli", phrase="Ei, Nara", request_id="synthetic-wake")
        cli._voice_recorder = _RecordedTake(first_wav)
        cli._voice_recording = cli._voice_mode = cli._voice_tts = cli._voice_continuous = True
        cli._voice_beep = lambda **_kwargs: None
        cli._voice_stt_model = lambda: "tiny"
        cli._voice_stop_and_transcribe()
        first_message = cli._pending_input.get_nowait()
        cli._agent_running = True  # the interactive TUI sets this before chat()
        first_response = cli.chat(first_message.text, voice_input=True)
        first_result = cli._last_turn_result or {}
        cli._agent_running = False
        if not triggered.is_set() or not first_cut.is_set():
            raise RuntimeError("synthetic barge did not cut the first TTS playback")
        correction = cli._pending_input.get_nowait()
        if not cli._voice_tts_done.wait(30):
            raise RuntimeError("cancelled TTS did not settle")
        if len(playback) != 1:
            raise RuntimeError("an old audio segment played after the barge-in")
        cli._agent_running = True
        corrected_response = cli.chat(correction.text, voice_input=True)
        cli._agent_running = False
        if not cli._voice_tts_done.wait(30):
            raise RuntimeError("correction TTS did not settle")

        events = [entry.payload for entry in store.events(mission_id)
                  if entry.event_type == "mission.voice_event_recorded"]
        kinds = [(event["kind"], event.get("presence")) for event in events]
        expected = [("wake", "listening"), ("transcript", "thinking"),
                    ("presence", "speaking"), ("presence", "listening"),
                    ("barge_in", "thinking"), ("presence", "speaking"),
                    ("presence", "followup")]
        if kinds != expected:
            raise RuntimeError(f"voice event order differs: {kinds!r}")
        if not first_result.get("interrupted"):
            raise RuntimeError("first LLM turn was not interrupted while TTS played")
        if not corrected_response or len(playback) < 2:
            raise RuntimeError("corrected turn did not produce a spoken answer")
        if cli.session_id != sid or cli.agent.session_id != sid:
            raise RuntimeError("voice correction changed the agent session")
        if any(event.get("session_id") != sid for event in events):
            raise RuntimeError("voice correction changed the mission session")
        transcript_hooks = [hook for hook in hooks if hook["event"] == "voice_transcript"]
        if (len(transcript_hooks) != 2 or not transcript_hooks[0].get("request_id")
                or transcript_hooks[0]["request_id"] == transcript_hooks[1].get("request_id")):
            raise RuntimeError("the correction did not get a new transcript request ID")
        if store.get(mission_id).status.value == "completed":
            raise RuntimeError("interrupted first answer completed the mission")

        report = {
            "status": "verified_synthetic_barge_in", "mission_id": mission_id,
            "session_id": sid, "first_audio_sha256": first_sha,
            "correction_audio_sha256": correction_sha,
            "first_transcript": first_message.text, "correction_transcript": correction.text,
            "first_turn_interrupted": first_result.get("interrupted"),
            "first_response": first_response, "corrected_response": corrected_response,
            "playback": playback, "voice_events": events, "hooks": hooks,
            "limits": ["wake event injected; acoustic detector not tested",
                       "microphone and speaker replaced at device seams",
                       "generated WAVs transcribed by local STT; no ambient recording",
                       "VAD sensitivity and physical audio latency not measured"],
        }
        output.joinpath("result.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report
    finally:
        cli_voice_mixin._emit_voice_hook = old_hook
        voice_mode.full_duplex_listen = old_listen
        voice_mode.play_audio_file = old_play
        voice_mode.stop_playback = old_stop


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", type=Path, help="disposable NARA_HOME; defaults to output/profile")
    args = parser.parse_args()
    report = run(args.output, args.profile)
    print(json.dumps({key: report[key] for key in ("status", "mission_id", "session_id")},
                     ensure_ascii=False))


if __name__ == "__main__":
    if sys.platform != "darwin":
        raise SystemExit("this opt-in gate uses macOS say")
    main()
