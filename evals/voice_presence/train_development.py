"""Train an experimental Ei, Nara model from audited private development clips."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import random
from typing import Any, Sequence
import wave

from evals.voice_presence.dataset import CATALOG, _catalog, _root, audit


def select_development(root_path: Path) -> tuple[Path, list[dict[str, Any]], str]:
    """Return only reviewed real development clips from an isolated catalog."""
    root = _root(root_path, create=False)
    report = audit(root)
    if report["issues"]:
        raise ValueError("dataset has blocking issues: " + "; ".join(report["issues"]))
    clips = [clip for clip in _catalog(root)["clips"]
             if clip["split"] == "development" and clip["source_kind"] != "synthetic"]
    if not {"positive", "negative"} <= {clip["label"] for clip in clips}:
        raise ValueError("training needs real positive and negative development clips")
    if any("wake_end_seconds" not in clip for clip in clips if clip["label"] == "positive"):
        raise ValueError("development positives need wake-end annotations")
    catalog_sha256 = hashlib.sha256((root / CATALOG).read_bytes()).hexdigest()
    return root, clips, catalog_sha256


def _pcm(root: Path, clip: dict[str, Any]):
    import numpy as np

    with wave.open(str(root / clip["path"]), "rb") as audio:
        raw = audio.readframes(audio.getnframes())
    if hashlib.sha256(raw).hexdigest() != clip["pcm_sha256"]:
        raise ValueError(f"development audio changed after audit: {clip['id']}")
    return np.frombuffer(raw, dtype="<i2")


def _reservoir(windows, limit: int, seed: int):
    rng = random.Random(seed)
    chosen = []
    for index, window in enumerate(windows):
        if index < limit:
            chosen.append(window)
        else:
            position = rng.randrange(index + 1)
            if position < limit:
                chosen[position] = window
    return chosen


def _training_data(root: Path, clips: list[dict[str, Any]], features):
    import numpy as np
    from evals.voice_presence.train_synthetic import RATE, training_windows

    positives, negatives = [], []
    for clip in clips:
        samples = _pcm(root, clip)
        if clip["label"] == "positive":
            # The synthetic trainer expects 0.5 s of trailing audio after the phrase.
            boundary = round(float(clip["wake_end_seconds"]) * RATE) + RATE // 2
            samples = np.pad(samples[:boundary], (0, max(0, boundary - len(samples))))
            windows = [window for window, _ in training_windows(samples, features, True)]
            if not windows:
                raise ValueError(f"positive clip needs more lead-in for embeddings: {clip['id']}")
            positives.extend(windows)
        else:
            stream = (window for index, (window, _) in enumerate(
                training_windows(samples, features, False)) if index % 25 == 0)
            seed = int(clip["pcm_sha256"][:16], 16)
            negatives.extend(_reservoir(stream, 100, seed))
    negatives = _reservoir(negatives, 1500, 0)
    if not positives or not negatives:
        raise ValueError("audio did not produce positive and negative training windows")
    return positives + negatives, [1.0] * len(positives) + [0.0] * len(negatives)


def run(root_path: Path, output_path: Path) -> dict[str, Any]:
    root, clips, catalog_sha256 = select_development(root_path)
    output = output_path.expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if output == repo or repo in output.parents or output == root or root in output.parents:
        raise ValueError("model output must be outside the checkout and dataset")
    if output.exists():
        raise ValueError("model output directory must be new")

    from pyopen_wakeword import OpenWakeWordFeatures
    from evals.voice_presence.train_synthetic import export_classifier

    features = OpenWakeWordFeatures.from_builtin()
    try:
        inputs, labels = _training_data(root, clips, features)
    finally:
        features.close()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    model = output / "ei_nara_development.tflite"
    export_classifier(inputs, labels, model)
    model.chmod(0o600)
    result = {"kind": "nara.voice.development_training", "promotion_ready": False,
              "holdout_evaluated": False, "catalog_sha256": catalog_sha256,
              "model_sha256": hashlib.sha256(model.read_bytes()).hexdigest(),
              "development_clips": len(clips), "positive_windows": int(sum(labels)),
              "negative_windows": len(labels) - int(sum(labels)),
              "source_kinds": {kind: sum(clip["source_kind"] == kind for clip in clips)
                               for kind in ("microphone", "imported_real")}}
    report = output / "report.json"
    with os.fdopen(os.open(report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                   "w", encoding="utf-8") as file:
        json.dump(result, file, ensure_ascii=False, indent=2, sort_keys=True)
        file.write("\n")
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path, help="private audited wake dataset")
    parser.add_argument("--output", required=True, type=Path, help="new private model directory")
    args = parser.parse_args(argv)
    print(json.dumps(run(args.root, args.output), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
