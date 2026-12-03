"""Opt-in macOS voice path: synthetic speech -> Nara CLI -> local LLM -> TTS WAV.

The wake is injected at the surface hook. This does not benchmark an acoustic detector
or play audio on the user's speakers. Run with a disposable NARA_HOME outside the repo.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
import wave
from pathlib import Path


class _RecordedTake:
    def __init__(self, path: Path):
        self.path = path

    def stop(self) -> str:
        return str(self.path)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _audio_summary(path: str) -> dict:
    with wave.open(path, "rb") as wav:
        return {"sha256": _sha256(Path(path)), "frames": wav.getnframes(),
                "sample_rate": wav.getframerate()}


def _prepare(profile: Path, output: Path) -> Path:
    for command in ("say", "ffmpeg"):
        if not shutil.which(command):
            raise RuntimeError(f"{command} is required on this macOS gate")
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
    aiff = output / "utterance.aiff"
    wav = output / "utterance.wav"
    subprocess.run(["say", "-v", "Luciana", "-o", str(aiff),
                    "Nara, diga olá em português."], check=True, timeout=30)
    subprocess.run(["ffmpeg", "-nostdin", "-y", "-loglevel", "error", "-i", str(aiff),
                    "-ar", "16000", "-ac", "1", "-c:a", "pcm_s16le", str(wav)],
                   check=True, timeout=30)
    return wav


def run(output: Path, profile: Path | None = None) -> dict:
    output = output.resolve()
    source_root = Path(__file__).resolve().parents[2]
    if output == source_root or source_root in output.parents:
        raise ValueError("choose an output directory outside the source checkout")
    profile = profile.resolve() if profile else output / "profile"
    if (profile == (Path.home() / ".nara").resolve()
            or profile == source_root or source_root in profile.parents):
        raise ValueError("choose a disposable profile outside the source checkout")
    configured = os.environ.get("NARA_HOME")
    if not configured or Path(configured).resolve() != profile:
        raise ValueError(f"set NARA_HOME={profile} before starting scripts/nara-python")
    if (output / "result.json").exists():
        raise ValueError("choose a fresh output directory so an earlier result cannot be reused")
    output.mkdir(parents=True, exist_ok=True)
    source = _prepare(profile, output)

    import importlib.util
    if importlib.util.find_spec("faster_whisper") is None:
        raise RuntimeError("install the stt-whisper PM extra in this disposable profile first")

    from cli import NaraCLI
    from nara_cli.cli_voice_mixin import _emit_voice_hook
    from plugins.mission_control.contracts import Mission
    from plugins.mission_control.store import MissionStore
    from tools import voice_mode

    spoken_audio: list[dict] = []
    old_player = voice_mode.play_audio_file
    voice_mode.play_audio_file = lambda path: spoken_audio.append(_audio_summary(path))
    take = output / "take.wav"
    shutil.copyfile(source, take)
    try:
        cli = NaraCLI(model="qwen3.5:4b", provider="custom", api_key="ollama",
                      base_url="http://127.0.0.1:11434/v1", max_turns=2,
                      run_budget=90, ignore_rules=True)
        if not cli._init_agent():
            raise RuntimeError("Nara could not initialize the local model session")
        sid = cli.session_id
        if cli.agent.session_id != sid:
            raise RuntimeError("CLI and AIAgent sessions differ before the voice turn")
        store = MissionStore.open_default()
        mission_id = f"voice-conversation-{uuid.uuid4().hex[:12]}"
        store.create(Mission(mission_id=mission_id, objective="conversar em português",
                             completion_criteria=["resposta falada"], session_id=sid))
        store.bind_goal(mission_id, {"session_id": sid, "authority": "mission_control"})
        _emit_voice_hook("voice_wake_detected", session_id=sid, surface="cli",
                         phrase="Ei, Nara", request_id="synthetic-wake-1")
        cli._voice_recorder = _RecordedTake(take)
        cli._voice_recording = True
        cli._voice_mode = True
        cli._voice_tts = True
        cli._voice_continuous = False
        cli._voice_beep = lambda **_kwargs: None
        cli._voice_stt_model = lambda: "tiny"
        cli._voice_stop_and_transcribe()
        message = cli._pending_input.get_nowait()
        response = cli.chat(message.text, voice_input=True)
        if cli.agent is None or cli.agent.session_id != sid:
            raise RuntimeError(
                f"CLI and AIAgent sessions differ: voice={sid}, "
                f"agent={getattr(cli.agent, 'session_id', None)}"
            )
        if not cli._voice_tts_done.wait(30):
            raise RuntimeError("TTS did not settle")
        mission = MissionStore.open_default().get(mission_id)
        event_kinds = {event.get("kind") for event in mission.voice_events.values()}
        if not {"wake", "transcript"} <= event_kinds or not response or not spoken_audio:
            raise RuntimeError("voice, agent, or speech handoff did not complete")
        if any(event.get("session_id") != sid for event in mission.voice_events.values()):
            raise RuntimeError("voice events changed session")
        report = {
            "status": "verified_local_path", "mission_id": mission_id, "session_id": sid,
            "source_audio_sha256": _sha256(source), "transcript": message.text,
            "agent_response": response, "spoken_audio": spoken_audio,
            "voice_events": list(mission.voice_events.values()),
            "limits": ["wake event injected; acoustic detector not tested",
                       "recorder substituted with generated WAV; no microphone capture",
                       "audio files observed before playback; speakers not used",
                       "one synthetic utterance and one local model run"],
        }
        output.joinpath("result.json").write_text(
            json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report
    finally:
        voice_mode.play_audio_file = old_player


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--profile", type=Path, help="reusable disposable NARA_HOME; defaults to output/profile")
    args = parser.parse_args()
    report = run(args.output, args.profile)
    print(json.dumps({key: report[key] for key in ("status", "mission_id", "session_id", "transcript")},
                     ensure_ascii=False))


if __name__ == "__main__":
    if sys.platform != "darwin":
        raise SystemExit("this opt-in gate uses macOS say")
    main()
