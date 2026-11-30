"""Dataset-driven wake-word benchmark; never promotes a detector without audio evidence."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import platform
import subprocess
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
    first_fire_seconds: float | None
    wake_latency_seconds: float | None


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
        wake_end = spec.get("wake_end_seconds")
        if wake_end is not None and (not spec["wake"] or isinstance(wake_end, bool)
                                     or not isinstance(wake_end, (int, float))
                                     or not math.isfinite(wake_end) or wake_end < 0):
            raise ValueError("wake_end_seconds requires a finite positive-sample annotation")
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
    from evals.voice_presence.dataset import CATALOG, PHRASE, _catalog, audit, holdout_sample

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
    expected = [holdout_sample(clip) for clip in _catalog(path.parent)["clips"]
                if clip["split"] == "holdout"]
    if samples != expected:
        raise ValueError("holdout samples differ from the audited catalog")
    return report["promotion_dataset_ready"]


def _measure(path: Path, detector: Any, expected_wake: bool,
             expected_hash: str | None = None,
             wake_end_seconds: float | None = None) -> tuple[int, float, float | None]:
    frame_length = int(getattr(detector, "frame_length", 1280))
    if frame_length <= 0:
        raise ValueError("wake detector frame_length must be positive")
    processed_samples, fires, active = 0, 0, False
    first_fire_seconds = None
    digest = hashlib.sha256() if expected_hash else None
    with wave.open(str(path), "rb") as wav:
        if wav.getnchannels() != 1 or wav.getsampwidth() != 2 or wav.getframerate() != _SAMPLE_RATE:
            raise ValueError(f"{path} must be mono PCM16 at 16 kHz")
        if wake_end_seconds is not None and wake_end_seconds > wav.getnframes() / _SAMPLE_RATE:
            raise ValueError("wake_end_seconds exceeds the audio clip")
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
                if first_fire_seconds is None:
                    first_fire_seconds = processed_samples / _SAMPLE_RATE
            active = triggered
    if digest is not None and digest.hexdigest() != expected_hash:
        raise ValueError(f"{path.name} PCM hash differs from the holdout manifest")
    return fires, processed_samples / _SAMPLE_RATE, first_fire_seconds


def _percentile(values: list[float], fraction: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * fraction
    lower = math.floor(index)
    return ordered[lower] + (ordered[math.ceil(index)] - ordered[lower]) * (index - lower)


def _sysctl(name: str) -> str | None:
    if platform.system() != "Darwin":
        return None
    try:
        return subprocess.run(["sysctl", "-n", name], capture_output=True, text=True,
                              check=True, timeout=2).stdout.strip() or None
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return None


def runtime_provenance(cfg: dict[str, Any]) -> dict[str, Any]:
    """Record non-secret parameters and current hardware without opening a mic."""
    from tools.wake_word import _confirmation_frames, _sensitivity, wake_phrase

    provider = str(cfg.get("provider") or "auto").strip().lower()
    model_ref = cfg.get("openwakeword")
    model_ref = model_ref.get("model") if isinstance(model_ref, dict) else None
    model = Path(str(model_ref)).expanduser() if model_ref else None
    model_digest = hashlib.sha256(model.read_bytes()).hexdigest() if model and model.is_file() else None
    selected = {"provider": provider, "phrase": wake_phrase(cfg),
                "sensitivity": _sensitivity(cfg),
                "confirmation_frames": _confirmation_frames(cfg)}
    config_sha256 = hashlib.sha256(json.dumps(selected, sort_keys=True).encode()).hexdigest()
    hardware = {"os": platform.system(), "os_version": platform.mac_ver()[0],
                "machine": platform.machine(), "cpu": _sysctl("machdep.cpu.brand_string"),
                "memory_bytes": _sysctl("hw.memsize")}
    return {"model_sha256": model_digest, "model_file": model.name if model else None,
            "config": selected, "config_sha256": config_sha256, "hardware": hardware,
            "identity_complete": bool(provider == "openwakeword" and model_digest
                             and selected["phrase"].casefold() == "ei, nara"
                             and hardware["os"] == "Darwin" and hardware["machine"]
                             and hardware["cpu"] and hardware["memory_bytes"])}


def evaluate(
    manifest_path: Path,
    detector_factory: Callable[[], Any],
    *, provenance: dict[str, Any] | None = None,
) -> dict[str, Any]:
    samples = load_manifest(manifest_path)
    audited_dataset_ready = _audited_holdout(manifest_path, samples)
    results = []
    for spec in samples:
        path = (manifest_path.parent / spec["path"]).resolve()
        detector = detector_factory()
        try:
            fires, processed_seconds, first_fire_seconds = _measure(
                path, detector, spec["wake"], spec.get("pcm_sha256"),
                spec.get("wake_end_seconds"))
        finally:
            close = getattr(detector, "close", None)
            if callable(close):
                close()
        results.append(SampleResult(
            sample_id=spec["id"], expected_wake=spec["wake"],
            detected=bool(fires), path=str(path),
            processed_seconds=processed_seconds, fires=fires,
            first_fire_seconds=first_fire_seconds,
            wake_latency_seconds=(first_fire_seconds - spec["wake_end_seconds"]
                                  if first_fire_seconds is not None
                                  and spec.get("wake_end_seconds") is not None else None),
        ))
    positives = [item for item in results if item.expected_wake]
    negatives = [item for item in results if not item.expected_wake]
    true_positive = sum(item.detected for item in positives)
    false_fires = sum(item.fires for item in negatives)
    negative_seconds = sum(item.processed_seconds for item in negatives)
    wake_latencies = [item.wake_latency_seconds for item in positives
                      if item.wake_latency_seconds is not None]
    annotated_positives = sum("wake_end_seconds" in spec for spec in samples if spec["wake"])
    return {
        "schema_version": 2,
        "kind": "nara.voice.wake_benchmark",
        "status": "measured",
        "audited_dataset_ready": audited_dataset_ready,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest(),
        "runtime_provenance": provenance,
        "wake_latency_annotated_positives": annotated_positives,
        "wake_latency_measured_positives": len(wake_latencies),
        "wake_latency_p50_seconds": _percentile(wake_latencies, 0.5),
        "wake_latency_p95_seconds": _percentile(wake_latencies, 0.95),
        "positive_samples": len(positives),
        "negative_samples": len(negatives),
        "negative_duration_seconds": negative_seconds,
        "detection_rate": true_positive / len(positives) if positives else None,
        "false_fires": false_fires,
        "false_fire_rate": sum(item.detected for item in negatives) / len(negatives) if negatives else None,
        "false_fires_per_hour": false_fires / (negative_seconds / 3600) if negative_seconds else None,
        "promotion_ready": (
            audited_dataset_ready and bool(provenance and provenance.get("identity_complete"))
            and annotated_positives == len(positives)
            and len(positives) >= 100 and negative_seconds >= _MIN_NEGATIVE_SECONDS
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
    config = load_wake_word_config()
    report = evaluate(args.manifest, lambda: _build_engine(config),
                      provenance=runtime_provenance(config))
    print(json.dumps(report, indent=2, sort_keys=True))
    return int(not report["promotion_ready"])


if __name__ == "__main__":
    raise SystemExit(main())
