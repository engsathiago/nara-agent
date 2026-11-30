from __future__ import annotations

import json
import wave

import pytest

from evals.voice_presence import benchmark
from evals.voice_presence.benchmark import evaluate


def _wav(path, value):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(int(value).to_bytes(2, "little", signed=True) * 1280)


def _wav_frames(path, values):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b"".join(int(value).to_bytes(2, "little", signed=True) * 1280
                                 for value in values))


class _Detector:
    frame_length = 1280

    def process(self, frame):
        return max(frame) > 0


def test_benchmark_measures_without_promoting_a_tiny_dataset(tmp_path):
    _wav(tmp_path / "positive.wav", 100)
    _wav(tmp_path / "negative.wav", 0)
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"samples": [
        {"id": "p1", "path": "positive.wav", "wake": True},
        {"id": "n1", "path": "negative.wav", "wake": False},
    ]}), encoding="utf-8")

    report = evaluate(manifest, _Detector)

    assert report["detection_rate"] == 1.0
    assert report["false_fires"] == 0
    assert report["promotion_ready"] is False


def test_hundred_positive_clips_cannot_replace_eight_hours_of_negatives(tmp_path, monkeypatch):
    samples = []
    for index in range(100):
        path = f"positive-{index}.wav"
        _wav(tmp_path / path, 100)
        samples.append({"id": f"p{index}", "path": path, "wake": True})
    _wav(tmp_path / "negative.wav", 0)
    samples.append({"id": "n1", "path": "negative.wav", "wake": False})
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"samples": samples}), encoding="utf-8")

    report = evaluate(manifest, _Detector)
    assert report["positive_samples"] == 100 and report["detection_rate"] == 1.0
    assert report["negative_duration_seconds"] == pytest.approx(0.08)
    assert report["promotion_ready"] is False

    # Even when all numerical thresholds pass, an ad hoc manifest cannot
    # establish that these clips were real, held out and independently audited.
    monkeypatch.setattr(benchmark, "_MIN_NEGATIVE_SECONDS", 0)
    assert evaluate(manifest, _Detector)["promotion_ready"] is False

    samples[1]["path"] = samples[0]["path"]
    manifest.write_text(json.dumps({"samples": samples}), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        evaluate(manifest, _Detector)


def test_negative_audio_counts_all_separated_false_activations(tmp_path):
    _wav(tmp_path / "positive.wav", 100)
    _wav_frames(tmp_path / "negative.wav", [100, 0, 100])
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"samples": [
        {"id": "p1", "path": "positive.wav", "wake": True},
        {"id": "n1", "path": "negative.wav", "wake": False},
    ]}), encoding="utf-8")

    report = evaluate(manifest, _Detector)
    assert report["false_fires"] == 2
    assert report["negative_duration_seconds"] == pytest.approx(0.24)
    assert report["false_fires_per_hour"] == pytest.approx(2 / (0.24 / 3600))
