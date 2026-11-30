"""Dataset-driven wake-word benchmark; never promotes a detector without audio evidence."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import wave
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Callable, Sequence


_SAMPLE_RATE = 16000
_MIN_NEGATIVE_SECONDS = 8 * 60 * 60


@dataclass(frozen=True)
class SampleResult:
    sample_id: str
    expected_wake: bool
    detected: bool
    path: str
    processed_seconds: float
    fires: int


def load_manifest(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    samples = payload.get("samples") if isinstance(payload, dict) else None
    if not isinstance(samples, list) or not samples:
        raise ValueError("voice benchmark manifest requires a non-empty samples list")
    ids, paths = set(), set()
    for spec in samples:
        if (not isinstance(spec, dict) or not isinstance(spec.get("id"), str) or not spec["id"].strip()
                or not isinstance(spec.get("path"), str) or not spec["path"].strip()
                or type(spec.get("wake")) is not bool):
            raise ValueError("voice benchmark samples require id, path and boolean wake")
        source = (path.parent / spec["path"]).resolve()
        expected_hash = spec.get("pcm_sha256")
        if expected_hash is not None and (not isinstance(expected_hash, str)
                or len(expected_hash) != 64
                or any(char not in "0123456789abcdef" for char in expected_hash)):
            raise ValueError("voice benchmark pcm_sha256 must be a lowercase SHA-256 hex digest")
        if spec["id"] in ids or source in paths:
            raise ValueError("voice benchmark has a duplicate sample id or audio path")
        ids.add(spec["id"])
        paths.add(source)
    return samples


def _audited_holdout(path: Path, samples: list[dict[str, Any]]) -> bool:
    """Only the private collector's current, fully audited holdout can be promoted.

    Older hand-written manifests remain useful for diagnostics, but their
    counts cannot establish a real PT-BR dataset or split isolation.
    """
    payload = json.loads(path.read_text(encoding="utf-8"))
    if payload.get("schema_version") != 2:
        return False
    from evals.voice_presence.dataset import CATALOG, PHRASE, _catalog, audit

    if payload.get("phrase") != PHRASE:
        raise ValueError("wake benchmark phrase differs from the product phrase")
    catalog_path = path.parent / CATALOG
    if not catalog_path.is_file():
        raise ValueError("audited holdout requires its private catalog")
    actual_hash = hashlib.sha256(catalog_path.read_bytes()).hexdigest()
    if payload.get("catalog_sha256") != actual_hash:
        raise ValueError("holdout catalog changed after manifest export")
    report = audit(path.parent)
    if report["issues"]:
        raise ValueError("holdout catalog failed audit: " + "; ".join(report["issues"]))
    expected = [{"id": clip["id"], "path": clip["path"], "wake": clip["wake"],
                 "pcm_sha256": clip["pcm_sha256"]}
                for clip in _catalog(path.parent)["clips"] if clip["split"] == "holdout"]
    if samples != expected:
        raise ValueError("holdout samples differ from the audited catalog")
    return report["promotion_dataset_ready"]


def _measure(path: Path, detector: Any, expected_wake: bool,
             expected_hash: str | None = None) -> tuple[int, float]:
    frame_length = int(getattr(detector, "frame_length", 1280))
    if frame_length <= 0:
        raise ValueError("wake detector frame_length must be positive")
    processed_samples, fires, active = 0, 0, False
    digest = hashlib.sha256() if expected_hash else None
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != _SAMPLE_RATE:
            raise ValueError(f"{path} must be mono PCM16 at 16 kHz")
        while raw := wav.readframes(frame_length):
            if digest is not None:
                digest.update(raw)
            # After a positive fires, keep reading the original bytes to check
            # the frozen hash without counting unprocessed audio as detector time.
            if expected_wake and fires:
                if digest is None:
                    break
                continue
            frame = array.array("h")
            frame.frombytes(raw)
            processed_samples += len(frame)
            if len(frame) < frame_length:
                frame.extend([0] * (frame_length - len(frame)))
            triggered = bool(detector.process(frame))
            if triggered and not active:
                fires += 1
            active = triggered
    if digest is not None and digest.hexdigest() != expected_hash:
        raise ValueError(f"{path.name} PCM hash differs from the holdout manifest")
    return fires, processed_samples / _SAMPLE_RATE


def evaluate(
    manifest_path: Path,
    detector_factory: Callable[[], Any],
) -> dict[str, Any]:
    samples = load_manifest(manifest_path)
    audited_dataset_ready = _audited_holdout(manifest_path, samples)
    results = []
    for spec in samples:
        path = (manifest_path.parent / spec["path"]).resolve()
        detector = detector_factory()
        try:
            fires, processed_seconds = _measure(
                path, detector, spec["wake"], spec.get("pcm_sha256"))
        finally:
            close = getattr(detector, "close", None)
            if callable(close):
                close()
        results.append(SampleResult(
            sample_id=spec["id"], expected_wake=spec["wake"],
            detected=bool(fires), path=str(path),
            processed_seconds=processed_seconds, fires=fires,
        ))
    positives = [item for item in results if item.expected_wake]
    negatives = [item for item in results if not item.expected_wake]
    true_positive = sum(item.detected for item in positives)
    false_fires = sum(item.fires for item in negatives)
    negative_seconds = sum(item.processed_seconds for item in negatives)
    return {
        "schema_version": 2,
        "kind": "nara.voice.wake_benchmark",
        "status": "measured",
        "audited_dataset_ready": audited_dataset_ready,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "positive_samples": len(positives),
        "negative_samples": len(negatives),
        "negative_duration_seconds": negative_seconds,
        "detection_rate": true_positive / len(positives) if positives else None,
        "false_fires": false_fires,
        "false_fire_rate": sum(item.detected for item in negatives) / len(negatives) if negatives else None,
        "false_fires_per_hour": false_fires / (negative_seconds / 3600) if negative_seconds else None,
        "promotion_ready": (
            audited_dataset_ready and len(positives) >= 100 and negative_seconds >= _MIN_NEGATIVE_SECONDS
            and true_positive / len(positives) >= 0.95 and false_fires <= 1
        ),
        "results": [asdict(item) for item in results],
    }


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Benchmark the configured Nara wake detector")
    parser.add_argument("manifest", type=Path)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    from tools.wake_word import _build_engine, load_wake_word_config
    report = evaluate(args.manifest, lambda: _build_engine(load_wake_word_config()))
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(not report["promotion_ready"])


if __name__ == "__main__":
    raise SystemExit(main())
