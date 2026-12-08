"""Real wake training must consume only audited development audio."""

import array
import hashlib
import json
from pathlib import Path
import sys
import types
import wave

import pytest

from evals.voice_presence.dataset import add_wav, annotate_wake_end
from evals.voice_presence.train_development import run, select_development


def _clip(path: Path, value: int) -> Path:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(16_000)
        output.writeframes(array.array("h", [value] * 32_000).tobytes())
    return path


def _add(root: Path, path: Path, value: int, label: str, split: str):
    return add_wav(root, _clip(path, value), label=label,
                   speaker=f"{split}-speaker", session=f"{split}-session",
                   split=split, source_kind="imported_real", scenario="reviewed fixture")


def test_selection_excludes_holdout_audio_and_requires_reviewed_end(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    positive = _add(root, tmp_path / "dev-pos.wav", 100, "positive", "development")
    negative = _add(root, tmp_path / "dev-neg.wav", 200, "negative", "development")
    held = _add(root, tmp_path / "held-pos.wav", 300, "positive", "holdout")
    _add(root, tmp_path / "held-neg.wav", 400, "negative", "holdout")
    annotate_wake_end(root, held["id"], 1.2)

    with pytest.raises(ValueError, match="development positives need wake-end annotations"):
        select_development(root)

    annotate_wake_end(root, positive["id"], 1.1)
    selected_root, clips, catalog_hash = select_development(root)
    assert selected_root == root
    assert {clip["id"] for clip in clips} == {positive["id"], negative["id"]}
    assert {clip["split"] for clip in clips} == {"development"}
    assert catalog_hash == hashlib.sha256((root / "catalog.json").read_bytes()).hexdigest()

    (root / negative["path"]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="dataset has blocking issues"):
        select_development(root)


def test_selection_rejects_synthetic_only_training(tmp_path):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    positive = _add(root, tmp_path / "dev-pos.wav", 100, "positive", "development")
    _add(root, tmp_path / "dev-neg.wav", 200, "negative", "development")
    _add(root, tmp_path / "held-pos.wav", 300, "positive", "holdout")
    _add(root, tmp_path / "held-neg.wav", 400, "negative", "holdout")
    annotate_wake_end(root, positive["id"], 1.1)
    catalog = root / "catalog.json"
    data = json.loads(catalog.read_text())
    for clip in data["clips"]:
        if clip["split"] == "development":
            clip["source_kind"] = "synthetic"
    catalog.write_text(json.dumps(data))

    with pytest.raises(ValueError, match="real positive and negative development clips"):
        select_development(root)


def test_training_pipeline_never_passes_holdout_to_features(tmp_path, monkeypatch):
    root = tmp_path / "private"
    root.mkdir(mode=0o700)
    positive = _add(root, tmp_path / "dev-pos.wav", 100, "positive", "development")
    _add(root, tmp_path / "dev-neg.wav", 200, "negative", "development")
    _add(root, tmp_path / "held-pos.wav", 300, "positive", "holdout")
    _add(root, tmp_path / "held-neg.wav", 400, "negative", "holdout")
    annotate_wake_end(root, positive["id"], 1.1)
    seen = []

    class Features:
        @classmethod
        def from_builtin(cls):
            return cls()

        def close(self):
            pass

    def windows(samples, _features, positive):
        seen.append((int(samples[0]), len(samples), positive))
        yield samples[:12], float(positive)

    def export(inputs, labels, model):
        assert len(inputs) == len(labels) == 2
        model.write_bytes(b"fixture-model")

    def frombuffer(raw, dtype):
        assert dtype == "<i2"
        samples = array.array("h")
        samples.frombytes(raw)
        return samples

    def pad(samples, widths):
        return samples + array.array("h", [0] * widths[1])

    monkeypatch.setitem(sys.modules, "numpy",
                        types.SimpleNamespace(frombuffer=frombuffer, pad=pad))
    monkeypatch.setitem(sys.modules, "pyopen_wakeword",
                        types.SimpleNamespace(OpenWakeWordFeatures=Features))
    monkeypatch.setitem(sys.modules, "evals.voice_presence.train_synthetic",
                        types.SimpleNamespace(RATE=16_000, training_windows=windows,
                                              export_classifier=export))
    output = tmp_path / "private-model"
    report = run(root, output)
    assert seen == [(100, 25_600, True), (200, 32_000, False)]
    assert report["promotion_ready"] is False
    assert report["holdout_evaluated"] is False
    assert (output / "ei_nara_development.tflite").read_bytes() == b"fixture-model"
    assert output.stat().st_mode & 0o077 == 0
    assert (output / "report.json").stat().st_mode & 0o077 == 0
