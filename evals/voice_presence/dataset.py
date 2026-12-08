"""Opt-in private audio collection and held-out manifest for the Nara wake benchmark."""

from __future__ import annotations

import argparse
import array
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sys
import uuid
import wave
from typing import Any, Callable, Sequence


RATE = 16_000
CATALOG = "catalog.json"
PHRASE = "Ei, Nara"
_IDENTIFIER = re.compile(r"[a-zA-Z0-9._-]{1,64}\Z")
_SPLITS = {"development", "holdout"}
_LABELS = {"positive", "negative"}
_SOURCES = {"microphone", "imported_real", "synthetic"}


def _root(path: Path, *, create: bool) -> Path:
    root = path.expanduser().resolve()
    repo = Path(__file__).resolve().parents[2]
    if root == repo or repo in root.parents:
        raise ValueError("private audio dataset must be outside the public Nara checkout")
    if create:
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
    if not root.is_dir():
        raise ValueError(f"dataset directory does not exist: {root}")
    if os.name == "posix" and root.stat().st_mode & 0o077:
        raise ValueError("dataset directory must be private (chmod 700)")
    return root


def _catalog(root: Path) -> dict[str, Any]:
    path = root / CATALOG
    if not path.exists():
        return {"schema_version": 1, "phrase": PHRASE, "clips": []}
    data = json.loads(path.read_text(encoding="utf-8"))
    if (not isinstance(data, dict) or data.get("schema_version") != 1
            or data.get("phrase") != PHRASE or not isinstance(data.get("clips"), list)):
        raise ValueError("invalid Nara wake dataset catalog")
    return data


def _save_catalog(root: Path, data: dict[str, Any]) -> None:
    target = root / CATALOG
    temporary = root / f".catalog-{uuid.uuid4().hex}.tmp"
    try:
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8") as output:
            output.write(json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def _wav_info(path: Path) -> tuple[float, str, int]:
    digest = hashlib.sha256()
    peak = 0
    processed_frames = 0
    try:
        with wave.open(str(path), "rb") as audio:
            if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate(), audio.getcomptype()) != (
                    1, 2, RATE, "NONE"):
                raise ValueError(f"{path.name} must be mono PCM16 WAV at 16 kHz")
            frames = audio.getnframes()
            if frames == 0:
                raise ValueError(f"{path.name} has no audio frames")
            while raw := audio.readframes(RATE):
                if len(raw) % 2:
                    raise ValueError(f"{path.name} contains incomplete PCM16 frames")
                processed_frames += len(raw) // 2
                digest.update(raw)
                samples = array.array("h")
                samples.frombytes(raw)
                if sys.byteorder != "little":
                    samples.byteswap()
                peak = max(peak, max(abs(value) for value in samples))
    except (wave.Error, EOFError) as exc:
        raise ValueError(f"{path.name} is not a readable PCM WAV") from exc
    if processed_frames != frames:
        raise ValueError(f"{path.name} is truncated: expected {frames}, read {processed_frames} frames")
    if peak <= 10:
        raise ValueError(f"{path.name} is silent or has a disconnected microphone")
    return frames / RATE, digest.hexdigest(), peak


def _metadata(*, label: str, speaker: str, session: str, split: str,
              source_kind: str, scenario: str) -> dict[str, str]:
    if label not in _LABELS or split not in _SPLITS or source_kind not in _SOURCES:
        raise ValueError("invalid label, split or source kind")
    if not _IDENTIFIER.fullmatch(speaker) or not _IDENTIFIER.fullmatch(session):
        raise ValueError("speaker and session must be pseudonymous IDs (letters, digits, ._-)")
    if not scenario.strip() or len(scenario) > 100:
        raise ValueError("scenario must describe the recording condition")
    return {"label": label, "speaker_id": speaker, "session_id": session,
            "split": split, "source_kind": source_kind, "scenario": scenario.strip()}


def _admit(root: Path, temporary: Path, metadata: dict[str, str]) -> dict[str, Any]:
    duration, digest, peak = _wav_info(temporary)
    data = _catalog(root)
    if any(clip.get("pcm_sha256") == digest for clip in data["clips"]):
        raise ValueError("duplicate PCM audio is already in the dataset")
    sample_id = uuid.uuid4().hex
    audio_dir = root / "audio"
    audio_dir.mkdir(mode=0o700, exist_ok=True)
    if os.name == "posix" and audio_dir.stat().st_mode & 0o077:
        raise ValueError("audio directory must be private (chmod 700)")
    target = audio_dir / f"{sample_id}.wav"
    temporary.replace(target)
    target.chmod(0o600)
    clip: dict[str, Any] = {"id": sample_id, "path": str(target.relative_to(root)),
                            "wake": metadata["label"] == "positive",
                            "duration_seconds": duration, "pcm_sha256": digest,
                            "peak": peak, **metadata}
    try:
        data["clips"].append(clip)
        _save_catalog(root, data)
    except Exception:
        target.unlink(missing_ok=True)
        raise
    return clip


def add_wav(root_path: Path, source: Path, *, label: str, speaker: str, session: str,
            split: str, source_kind: str, scenario: str) -> dict[str, Any]:
    """Copy an existing real or synthetic PCM WAV into a private catalog."""
    if source_kind == "microphone":
        raise ValueError("only record_wav may label a clip as microphone capture")
    root = _root(root_path, create=True)
    metadata = _metadata(label=label, speaker=speaker, session=session, split=split,
                         source_kind=source_kind, scenario=scenario)
    source = source.expanduser().resolve(strict=True)
    temporary = root / f".incoming-{uuid.uuid4().hex}.wav"
    try:
        with source.open("rb") as input_file, os.fdopen(
                os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as output:
            shutil.copyfileobj(input_file, output)
        return _admit(root, temporary, metadata)
    finally:
        temporary.unlink(missing_ok=True)


def _capture_pcm(seconds: float, device: int | str | None) -> bytes:
    from pm.extras import install_hint
    from tools.voice_mode import _import_audio

    try:
        sd, _ = _import_audio()
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            f"microphone capture unavailable: {exc}; install the optional audio backend with "
            f"`{install_hint('audio-io')}` if PM could not enable it automatically") from exc

    recording = sd.rec(round(seconds * RATE), samplerate=RATE, channels=1,
                       dtype="int16", blocking=True, device=device)
    return recording.tobytes()


def record_wav(root_path: Path, *, seconds: float, label: str, speaker: str,
               session: str, split: str, scenario: str, device: int | str | None = None,
               capture: Callable[[float, int | str | None], bytes] = _capture_pcm) -> dict[str, Any]:
    """Record only when called explicitly; importing/auditing never opens the mic."""
    if not (1 <= seconds <= 600):
        raise ValueError("recording duration must be from 1 to 600 seconds")
    root = _root(root_path, create=True)
    metadata = _metadata(label=label, speaker=speaker, session=session, split=split,
                         source_kind="microphone", scenario=scenario)
    temporary = root / f".recording-{uuid.uuid4().hex}.wav"
    try:
        pcm = capture(seconds, device)
        if len(pcm) != round(seconds * RATE) * 2:
            raise ValueError("microphone returned an incomplete PCM16 recording")
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "wb") as output, wave.open(output, "wb") as audio:
            audio.setnchannels(1)
            audio.setsampwidth(2)
            audio.setframerate(RATE)
            audio.writeframes(pcm)
        return _admit(root, temporary, metadata)
    finally:
        temporary.unlink(missing_ok=True)


def audit(root_path: Path) -> dict[str, Any]:
    """Verify audio bytes and split isolation before emitting a holdout manifest."""
    root = _root(root_path, create=False)
    clips = _catalog(root)["clips"]
    issues: list[str] = []
    ids: set[str] = set()
    digests: set[str] = set()
    speakers: dict[str, set[str]] = {split: set() for split in _SPLITS}
    sessions: dict[str, set[str]] = {split: set() for split in _SPLITS}
    counts = {split: {label: 0 for label in _LABELS} for split in _SPLITS}
    holdout_negative_seconds = 0.0
    holdout_annotated_positive = 0
    for clip in clips:
        if not isinstance(clip, dict):
            issues.append("invalid clip record in catalog")
            continue
        try:
            sample_id = clip["id"]
            if not isinstance(sample_id, str) or sample_id in ids:
                raise ValueError("duplicate or invalid sample id")
            ids.add(sample_id)
            meta = _metadata(label=clip["label"], speaker=clip["speaker_id"],
                             session=clip["session_id"], split=clip["split"],
                             source_kind=clip["source_kind"], scenario=clip["scenario"])
            relative = Path(clip["path"])
            source = (root / relative).resolve(strict=True)
            if relative.is_absolute() or root not in source.parents:
                raise ValueError("audio path escapes private dataset root")
            duration, digest, _peak = _wav_info(source)
            if digest != clip["pcm_sha256"] or digest in digests:
                raise ValueError("audio hash mismatch or duplicate PCM")
            digests.add(digest)
            if abs(duration - clip["duration_seconds"]) > 1 / RATE:
                raise ValueError("audio duration changed")
            wake_end = clip.get("wake_end_seconds")
            if wake_end is not None and (meta["label"] != "positive"
                                         or isinstance(wake_end, bool)
                                         or not isinstance(wake_end, (int, float))
                                         or not math.isfinite(wake_end)
                                         or not 0 <= wake_end <= duration):
                raise ValueError("invalid end-of-wake annotation")
            split = meta["split"]
            speakers[split].add(meta["speaker_id"])
            sessions[split].add(meta["session_id"])
            counts[split][meta["label"]] += 1
            if split == "holdout" and meta["source_kind"] == "synthetic":
                issues.append(f"{sample_id}: synthetic clip cannot enter real holdout")
            if split == "holdout" and meta["label"] == "negative":
                holdout_negative_seconds += duration
            if split == "holdout" and meta["label"] == "positive" and wake_end is not None:
                holdout_annotated_positive += 1
        except (KeyError, OSError, TypeError, ValueError) as exc:
            issues.append(f"{clip.get('id', 'unknown')}: {exc}")
    for kind, split_sets in (("speaker", speakers), ("session", sessions)):
        overlap = split_sets["development"] & split_sets["holdout"]
        if overlap:
            issues.append(f"{kind} leakage between development and holdout: {sorted(overlap)}")
    if any(counts[split][label] == 0 for split in _SPLITS for label in _LABELS):
        issues.append("both splits need positive and negative clips")
    return {"schema_version": 1, "phrase": PHRASE, "clips": len(clips),
            "counts": counts, "holdout_negative_seconds": holdout_negative_seconds,
            "holdout_annotated_positive": holdout_annotated_positive,
            "speaker_overlap": sorted(speakers["development"] & speakers["holdout"]),
            "session_overlap": sorted(sessions["development"] & sessions["holdout"]),
            "issues": issues,
            "promotion_dataset_ready": not issues and counts["holdout"]["positive"] >= 100
            and holdout_negative_seconds >= 8 * 3600
            and holdout_annotated_positive == counts["holdout"]["positive"]}


def annotate_wake_end(root_path: Path, sample_id: str, seconds: float) -> dict[str, Any]:
    """Store the reviewed end of the spoken wake phrase in an existing clip."""
    root = _root(root_path, create=False)
    data = _catalog(root)
    clip = next((item for item in data["clips"] if item["id"] == sample_id), None)
    if clip is None or clip.get("label") != "positive":
        raise ValueError("annotation requires an existing positive sample id")
    duration, digest, _peak = _wav_info(root / clip["path"])
    if digest != clip["pcm_sha256"]:
        raise ValueError("audio hash changed before annotation")
    if not math.isfinite(seconds) or not 0 <= seconds <= duration:
        raise ValueError("wake phrase end must be within the audio clip")
    clip["wake_end_seconds"] = seconds
    _save_catalog(root, data)
    return clip


def holdout_sample(clip: dict[str, Any]) -> dict[str, Any]:
    sample = {"id": clip["id"], "path": clip["path"], "wake": clip["wake"],
              "pcm_sha256": clip["pcm_sha256"]}
    if clip.get("wake_end_seconds") is not None:
        sample["wake_end_seconds"] = clip["wake_end_seconds"]
    return sample


def export_holdout(root_path: Path) -> Path:
    root = _root(root_path, create=False)
    report = audit(root)
    if report["issues"]:
        raise ValueError("dataset has blocking issues: " + "; ".join(report["issues"]))
    catalog_bytes = (root / CATALOG).read_bytes()
    samples = [holdout_sample(clip) for clip in _catalog(root)["clips"]
               if clip["split"] == "holdout"]
    target = root / "holdout.json"
    temporary = root / f".holdout-{uuid.uuid4().hex}.tmp"
    try:
        with os.fdopen(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
                       "w", encoding="utf-8") as output:
            output.write(json.dumps({"schema_version": 2, "phrase": PHRASE,
                                     "catalog_sha256": hashlib.sha256(catalog_bytes).hexdigest(),
                                     "samples": samples}, indent=2, sort_keys=True) + "\n")
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)
    return target


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("add", "record"):
        command = commands.add_parser(name)
        command.add_argument("--root", required=True, type=Path)
        command.add_argument("--label", required=True, choices=sorted(_LABELS))
        command.add_argument("--speaker", required=True)
        command.add_argument("--session", required=True)
        command.add_argument("--split", required=True, choices=sorted(_SPLITS))
        command.add_argument("--scenario", required=True)
        if name == "add":
            command.add_argument("--file", required=True, type=Path)
            command.add_argument("--source-kind", required=True,
                                 choices=["imported_real", "synthetic"])
        else:
            command.add_argument("--seconds", required=True, type=float)
            command.add_argument("--device")
    for name in ("audit", "export-holdout"):
        commands.add_parser(name).add_argument("--root", required=True, type=Path)
    annotation = commands.add_parser("annotate-end")
    annotation.add_argument("--root", required=True, type=Path)
    annotation.add_argument("--id", required=True)
    annotation.add_argument("--seconds", required=True, type=float)
    args = parser.parse_args(argv)
    if args.command == "add":
        result = add_wav(args.root, args.file, label=args.label, speaker=args.speaker,
                         session=args.session, split=args.split,
                         source_kind=args.source_kind, scenario=args.scenario)
    elif args.command == "record":
        print(f"Recording {args.seconds:g} seconds from the microphone now...", file=sys.stderr)
        result = record_wav(args.root, seconds=args.seconds, label=args.label,
                            speaker=args.speaker, session=args.session, split=args.split,
                            scenario=args.scenario, device=args.device)
    elif args.command == "annotate-end":
        result = annotate_wake_end(args.root, args.id, args.seconds)
    elif args.command == "audit":
        result = audit(args.root)
    else:
        target = export_holdout(args.root)
        result = {"holdout_manifest": str(target), "audit": audit(args.root)}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
