"""Replay synthetic Brazilian Portuguese phrases through a local ASR baseline on macOS."""

import argparse
import json
import re
import subprocess
import tempfile
import time
import wave
from pathlib import Path


CASES = (
    ("Ei, Nara!", True),
    ("Ei, Nara, que horas são?", True),
    ("Oi, Lara!", False),
    ("Ei, Mara!", False),
    ("Nara, que horas são?", False),
    ("A previsão é de chuva.", False),
)


def run_probe(model_dir: Path, voices: list[str]) -> dict:
    try:
        from faster_whisper import WhisperModel
    except ModuleNotFoundError as exc:
        if exc.name != "faster_whisper":
            raise
        raise SystemExit(
            "Este Python precisa de faster-whisper. No ambiente da Nara, execute "
            "nara pm install --extra stt-whisper e repita o ensaio com scripts/nara-python. "
            "Também é possível usar um Python que já tenha faster-whisper."
        ) from None

    model = WhisperModel(str(model_dir.resolve(strict=True)), device="cpu", compute_type="int8",
                         local_files_only=True)
    rows = []
    with tempfile.TemporaryDirectory(prefix="nara-synthetic-asr-") as tmp:
        aiff, wav = Path(tmp) / "sample.aiff", Path(tmp) / "sample.wav"
        for voice in voices:
            for phrase, expected in CASES:
                aiff.unlink(missing_ok=True)
                subprocess.run(["say", "-v", voice, "-o", str(aiff), phrase], check=True, timeout=30)
                subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(aiff),
                                "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le", str(wav)], check=True, timeout=30)
                with wave.open(str(wav)) as audio:
                    duration = audio.getnframes() / audio.getframerate()
                if duration == 0:
                    raise ValueError(f"Speech synthesis produced empty audio for {voice}")
                start = time.perf_counter()
                segments, _ = model.transcribe(str(wav), language="pt", beam_size=1,
                                               temperature=0, condition_on_previous_text=False)
                transcript = " ".join(segment.text.strip() for segment in segments)
                elapsed = time.perf_counter() - start
                matched = re.findall(r"\w+", transcript.casefold())[:2] == ["ei", "nara"]
                rows.append(dict(voice=voice, phrase=phrase, expected=expected, transcript=transcript,
                                 matched=matched, audio_seconds=duration, asr_seconds=elapsed))
    return dict(kind="nara.voice.synthetic_asr", model_snapshot=model_dir.resolve().name,
                positive_clips=sum(row["expected"] for row in rows),
                positive_matches=sum(row["expected"] and row["matched"] for row in rows),
                negative_clips=sum(not row["expected"] for row in rows),
                false_matches=sum(not row["expected"] and row["matched"] for row in rows),
                results=rows)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", required=True, type=Path)
    parser.add_argument("--voice", action="append", help="installed macOS pt_BR voice, repeatable")
    args = parser.parse_args()
    print(json.dumps(run_probe(args.model_dir, args.voice or ["Luciana"]), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
