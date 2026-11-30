"""Private Ei Nara data must be valid, isolated and benchmark compatible."""

from __future__ import annotations

import array
import json
from pathlib import Path
import wave

import pytest

from evals.voice_presence.benchmark import evaluate, load_manifest
from evals.voice_presence.dataset import (RATE, _capture_pcm, add_wav, annotate_wake_end,
                                          audit, export_holdout, record_wav)


def _wav(path: Path, value: int, *, rate: int = RATE) -> Path:
    samples = array.array("h", [value + index % 5 for index in range(rate)])
    with wave.open(str(path), "wb") as audio:
        audio.setnchannels(1)
        audio.setsampwidth(2)
        audio.setframerate(rate)
        audio.writeframes(samples.tobytes())
    return path


def _add(root: Path, source: Path, *, label: str, speaker: str, session: str,
         split: str, source_kind: str = "imported_real") -> dict:
    return add_wav(root, source, label=label, speaker=speaker, session=session,
                   split=split, source_kind=source_kind, scenario="owned fixture")


def test_holdout_manifest_excludes_development_and_reports_insufficient_audio(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    _add(root, _wav(tmp_path / "dev-pos.wav", 100), label="positive",
         speaker="person-a", session="room-a", split="development")
    _add(root, _wav(tmp_path / "dev-neg.wav", 200), label="negative",
         speaker="person-a", session="room-a", split="development")
    held_positive = _add(root, _wav(tmp_path / "held-pos.wav", 300), label="positive",
                         speaker="person-b", session="room-b", split="holdout")
    held_negative = _add(root, _wav(tmp_path / "held-neg.wav", 400), label="negative",
                         speaker="person-b", session="room-b", split="holdout")

    report = audit(root)
    assert report["issues"] == []
    assert report["promotion_dataset_ready"] is False
    assert report["holdout_negative_seconds"] == 1
    manifest = export_holdout(root)
    exported = json.loads(manifest.read_text(encoding="utf-8"))
    assert exported["schema_version"] == 2
    assert exported["phrase"] == "Ei, Nara"
    samples = load_manifest(manifest)
    assert {sample["id"] for sample in samples} == {held_positive["id"], held_negative["id"]}
    assert all((root / sample["path"]).is_file() for sample in samples)
    assert (root / "catalog.json").stat().st_mode & 0o077 == 0
    assert manifest.stat().st_mode & 0o077 == 0
    assert all(path.stat().st_mode & 0o077 == 0 for path in (root / "audio").glob("*.wav"))

    class NeverWake:
        frame_length = 1280

        def process(self, _frame):
            return False

    _wav(root / held_positive["path"], 999)
    with pytest.raises(ValueError, match="audio hash mismatch"):
        evaluate(manifest, NeverWake)


def test_holdout_benchmark_rejects_catalog_change_after_export(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    _add(root, _wav(tmp_path / "dev-pos.wav", 100), label="positive",
         speaker="person-a", session="room-a", split="development")
    _add(root, _wav(tmp_path / "dev-neg.wav", 200), label="negative",
         speaker="person-a", session="room-a", split="development")
    _add(root, _wav(tmp_path / "held-pos.wav", 300), label="positive",
         speaker="person-b", session="room-b", split="holdout")
    _add(root, _wav(tmp_path / "held-neg.wav", 400), label="negative",
         speaker="person-b", session="room-b", split="holdout")
    manifest = export_holdout(root)

    class NeverWake:
        frame_length = 1280

        def process(self, _frame):
            return False

    assert evaluate(manifest, NeverWake)["audited_dataset_ready"] is False
    catalog = root / "catalog.json"
    catalog.write_text(catalog.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="catalog changed"):
        evaluate(manifest, NeverWake)


def test_end_annotation_survives_export_and_requires_audio_review(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    _add(root, _wav(tmp_path / "dev-positive.wav", 200), label="positive",
         speaker="person-b", session="room-b", split="development")
    _add(root, _wav(tmp_path / "dev-negative.wav", 300), label="negative",
         speaker="person-b", session="room-b", split="development")
    clip = _add(root, _wav(tmp_path / "positive.wav", 100), label="positive",
                speaker="person-a", session="room-a", split="holdout")
    _add(root, _wav(tmp_path / "negative.wav", 400), label="negative",
         speaker="person-a", session="room-a", split="holdout")
    with pytest.raises(ValueError, match="within the audio clip"):
        annotate_wake_end(root, clip["id"], 2.0)
    annotate_wake_end(root, clip["id"], 0.4)
    assert audit(root)["holdout_annotated_positive"] == 1
    manifest = export_holdout(root)
    assert load_manifest(manifest)[0]["wake_end_seconds"] == 0.4


def test_split_leakage_and_synthetic_holdout_block_export(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    _add(root, _wav(tmp_path / "a.wav", 100), label="positive",
         speaker="person-a", session="session-a", split="development")
    _add(root, _wav(tmp_path / "b.wav", 200), label="negative",
         speaker="person-a", session="session-a", split="development")
    _add(root, _wav(tmp_path / "c.wav", 300), label="positive",
         speaker="person-a", session="session-b", split="holdout", source_kind="synthetic")
    _add(root, _wav(tmp_path / "d.wav", 400), label="negative",
         speaker="person-b", session="session-a", split="holdout")

    report = audit(root)
    assert report["speaker_overlap"] == ["person-a"]
    assert report["session_overlap"] == ["session-a"]
    assert any("synthetic" in issue for issue in report["issues"])
    assert report["promotion_dataset_ready"] is False
    with pytest.raises(ValueError, match="blocking issues"):
        export_holdout(root)


def test_record_opt_in_validates_pcm_and_tamper_before_benchmark(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    pcm = array.array("h", [120] * RATE).tobytes()
    calls = []

    def capture(seconds, device):
        calls.append((seconds, device))
        return pcm

    clip = record_wav(root, seconds=1, label="positive", speaker="person-a",
                      session="session-a", split="development", scenario="quiet",
                      capture=capture)
    assert calls == [(1, None)]
    assert clip["source_kind"] == "microphone"
    assert clip["duration_seconds"] == 1
    with pytest.raises(ValueError, match="duplicate PCM"):
        record_wav(root, seconds=1, label="positive", speaker="person-a",
                   session="session-a", split="development", scenario="quiet",
                   capture=capture)
    assert len(json.loads((root / "catalog.json").read_text())["clips"]) == 1

    source = root / clip["path"]
    _wav(source, 999)
    assert any("audio hash mismatch" in issue for issue in audit(root)["issues"])
    source.write_bytes(source.read_bytes()[:-10])
    assert any("truncated" in issue for issue in audit(root)["issues"])
    with pytest.raises(ValueError, match="PCM16 WAV at 16 kHz"):
        _add(root, _wav(tmp_path / "wrong-rate.wav", 55, rate=8000), label="negative",
             speaker="person-a", session="session-a", split="development")
    with pytest.raises(ValueError, match="only record_wav"):
        _add(root, _wav(tmp_path / "fake-mic.wav", 55), label="negative",
             speaker="person-a", session="session-a", split="development",
             source_kind="microphone")


def test_capture_uses_voice_mode_lazy_extra_without_opening_real_microphone(monkeypatch):
    from tools import voice_mode

    pcm = array.array("h", [120] * RATE).tobytes()
    calls = []

    class FakeAudio:
        def rec(self, frames, *, samplerate, channels, dtype, blocking, device):
            calls.append((frames, samplerate, channels, dtype, blocking, device))
            return self

        def tobytes(self):
            return pcm

    monkeypatch.setattr(voice_mode, "_import_audio", lambda: (FakeAudio(), None))
    assert _capture_pcm(1, "fake-input") == pcm
    assert calls == [(RATE, RATE, 1, "int16", True, "fake-input")]

    def unavailable():
        raise ImportError("audio-io unavailable")

    monkeypatch.setattr(voice_mode, "_import_audio", unavailable)
    with pytest.raises(RuntimeError, match="nara pm install --extra audio-io"):
        _capture_pcm(1, None)
