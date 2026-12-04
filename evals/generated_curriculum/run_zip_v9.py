"""Prepare and run the opt-in, evaluation-only native ZIP v9 protocol."""

import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
from urllib.request import urlopen
import warnings
import zipfile

from nara_constants import reset_nara_home_override, set_nara_home_override
from plugins.mission_control.learning_canary import SkillCanaryEvaluator
from plugins.mission_control.learning_cli import open_learning_lab
from plugins.mission_control.learning_deployment import skill_artifact
from plugins.mission_control.learning_fabric import LearningFabric
from plugins.mission_control.learning_failure import EvaluationFailure
from plugins.mission_control.learning_runner import ProcessEvaluator
from plugins.mission_control.study_oracle_zip import build_archive, grade_manifest, reference_manifest
from plugins.mission_control.study_oracles import DOCKER_FAMILY, prepare

PANEL = Path(__file__).with_name("zip_metadata_v9_preregistered.json")
PANEL_HASH = "3f4f3ab20ace122fe6874b0855d11ad70ae8ff965d4f332128324698ffbc5f63"
MODEL = "qwen3.5:4b"
MODEL_HASH = "7f3251fa6878a78a606bcb3c074283306e5ad2ea411a7774a9dd98a4bc7f2d13"
SOURCE_HASH = "14b643a9323c8d73a9d5f0b8b420256d5915fc639a15ea43b708dd6b9162e97f"
ORACLE_HASHES = {
    "study_oracle_zip.py": "20ae4131cfdffffb373974d4daa1e4d3824f4d8d6c8779e4cbfe6c470fe57b01",
    "study_docker_artifacts.py": "c1bbb4f908d56d8688b181d5e325b5535896e838432c77c19c721eeead2f5698",
    "study_docker_runner.py": "781397f1087fdd73b7be9690b4b34f620aad565d13f916b3e6b0322003fa9446",
}
ARCHIVE_HASHES = {
    "practice": "b97e8f99be0bcb7ac8c58bf71d5cf70bbc455e5a66beee56bd7b3fd4c8268b8a",
    "transfer": "9e5660dce3d3a5c3bd26806d4acbacb4a618582de076dc189ba441b9c19c0515",
    "canary": "c78790ce03aa9cce0e1db91ab227ec33c9001f07bede7abb2d233702c3b034a6",
}
URL = "http://127.0.0.1:11434"
OBJECTIVE = ("Study how to inspect ZIP entries without extracting and write a JSON manifest with files "
             "(sorted literal regular-member names), total_file_bytes (uncompressed bytes), "
             "and directory_count. Preserve each entry's identity when names repeat.")
REMAINING_SECONDS = 509.574  # Includes the two development runs in the 600-second limit.


def _sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _require_hash(path, digest):
    if _sha(path) != digest:
        raise ValueError(f"preregistered input changed: {path.name}")


def _write(path, payload):
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def prepare_inputs(root):
    started = time.monotonic()
    _require_hash(PANEL, PANEL_HASH)
    repo = Path(__file__).resolve().parents[2]
    source_dir = repo / "plugins" / "mission_control"
    for name, digest in ORACLE_HASHES.items():
        _require_hash(source_dir / name, digest)
    root.mkdir(mode=0o700)
    home = root / "profile"
    home.mkdir()
    shutil.copytree(repo / "extensions/nara_temporal_memory/nara_temporal", home / "plugins/nara_temporal")
    _write(home / "config.yaml", {
        "model": {"provider": "custom", "default": MODEL, "base_url": URL + "/v1", "api_key": "local-eval"},
        "memory": {"provider": "nara_temporal"},
        "auxiliary": {"transient_retries": 0, "nara_media_study": {"reasoning_effort": "none"}},
    })
    snippet = "\n\n".join(inspect.getsource(method) for method in
                            (zipfile.ZipFile.infolist, zipfile.ZipFile.getinfo,
                             zipfile.ZipInfo.is_dir, zipfile.ZipInfo.__init__))
    source_path = root / "reference.txt"
    source_path.write_text(snippet, encoding="utf-8")
    _require_hash(source_path, SOURCE_HASH)
    profile_token = set_nara_home_override(home)
    try:
        source = LearningFabric.open_default().ingest_file(source_path, modality="document",
                                                          version="Python 3.14.9", license_name="PSF-2.0")
        if open_learning_lab().source_fabric.source(source["source_id"])["source_hash"] != SOURCE_HASH:
            raise ValueError("study profile could not open the frozen source")
    finally:
        reset_nara_home_override(profile_token)
    exported = prepare(root / "protocol", MODEL, URL + "/v1", family=DOCKER_FAMILY)
    hashes = {}
    for mode in ("transfer", "canary"):
        path = root / "protocol" / (mode + ".py")
        _require_hash(path, exported["system"]["oracle_sources"][mode])
        text = path.read_text(encoding="utf-8")
        if text.count(" or name in names") != 1:
            raise ValueError("duplicate-member input guard changed")
        path.write_text(text.replace(" or name in names", ""), encoding="utf-8")
        hashes[mode] = _sha(path)
    _verify_panel(root)
    _write(root / "frozen.json", {
        "panel_sha256": PANEL_HASH, "model_digest": MODEL_HASH, "source_id": source["source_id"],
        "source_sha256": SOURCE_HASH, "evaluation_only": True, "exported": exported["system"],
        "evaluators": hashes, "prepare_seconds": time.monotonic() - started,
    })


def _verify_panel(root):
    panel = _read(PANEL)
    for split, digest in ARCHIVE_HASHES.items():
        case = panel[split]
        with warnings.catch_warnings():
            warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
            archive = build_archive(root / (split + ".zip"), case["members"])
        _require_hash(archive, digest)
        expected = case["expected"]
        if (reference_manifest(archive) != expected
                or grade_manifest({**expected, "files": sorted(set(expected["files"]))}, expected)
                or grade_manifest({**expected, "total_file_bytes": expected["total_file_bytes"] + 1}, expected)):
            raise ValueError(f"oracle precheck failed for {split}")


def _verify(root, frozen_digest):
    _require_hash(root / "frozen.json", frozen_digest)
    _require_hash(PANEL, PANEL_HASH)
    _require_hash(root / "reference.txt", SOURCE_HASH)
    frozen = _read(root / "frozen.json")
    for mode, digest in frozen["evaluators"].items():
        _require_hash(root / "protocol" / (mode + ".py"), digest)
    with urlopen(URL + "/api/tags", timeout=4) as response:
        models = json.load(response)["models"]
    if not any(row["name"] == MODEL and row["digest"] == MODEL_HASH for row in models):
        raise ValueError("local model digest differs from preregistration")
    return frozen


def generate(root, frozen_digest):
    started = time.monotonic()
    frozen = _verify(root, frozen_digest)
    (root / "generation.started").touch(exist_ok=False)
    env = {key: value for key, value in os.environ.items() if key in {"PATH", "LANG", "TZ"}}
    env["NARA_HOME"] = str(root / "profile")
    with (root / "generation.stdout").open("wb") as stdout, (root / "generation.stderr").open("wb") as stderr:
        subprocess.run([sys.executable, "-m", "nara_cli.main", "mission", "learn-media-study",
                        frozen["source_id"], "--objective", OBJECTIVE],
                       env=env, stdout=stdout, stderr=stderr, timeout=90, check=True)
    study = _read(root / "generation.stdout")
    if study["status"] != "candidate" or study["model"] != MODEL:
        raise ValueError("study did not issue the declared candidate")
    _write(root / "candidate.json", {
        "candidate_id": study["candidate"]["candidate_id"], "candidate_receipt_sha256": _sha(root / "generation.stdout"),
        "generation_seconds": time.monotonic() - started,
    })


def _score(root, split, candidate, arm, deadline, report, skill=None):
    remaining = deadline - time.monotonic()
    if remaining <= 12:
        raise TimeoutError("insufficient budget for supervised evaluator cleanup")
    mode = "canary" if skill else "transfer"
    case = _read(PANEL)[split]
    expected = case.pop("expected")
    evaluator_type = SkillCanaryEvaluator if skill else ProcessEvaluator
    kwargs = {"skill_name": skill[0], "skill_bytes": skill[1], "candidate_variant": arm == "candidate"} if skill else {}
    evaluator = evaluator_type(root / "protocol" / (mode + ".py"), root / "evidence",
                               timeout=min(75, remaining), **kwargs)
    frozen = _read(root / "frozen.json")
    if evaluator.sha256 != frozen["evaluators"][mode]:
        raise ValueError("frozen evaluator changed")
    try:
        result = evaluator(candidate, case)
    except EvaluationFailure as failure:
        report["observations"].append({"split": split, "arm": arm, "score": None, "failure": failure.evidence})
        raise
    observation = json.loads(result["feedback"])
    if observation["expected"] != expected:
        raise ValueError("runtime oracle differs from preregistered answer")
    report["observations"].append({"split": split, "arm": arm, **result})
    return result["score"]


def evaluate(root, frozen_digest):
    started = time.monotonic()
    frozen = _verify(root, frozen_digest)
    generation = _read(root / "candidate.json")
    _require_hash(root / "generation.stdout", generation["candidate_receipt_sha256"])
    deadline = started + REMAINING_SECONDS - frozen["prepare_seconds"] - generation["generation_seconds"]
    (root / "evaluation.started").touch(exist_ok=False)
    profile_token = set_nara_home_override(root / "profile")
    report = {"evaluation_only": True, "observations": [], "status": "failed"}
    try:
        lab = open_learning_lab()
        candidate = lab.load(generation["candidate_id"])
        if json.loads(json.dumps(candidate.to_dict())) != _read(root / "generation.stdout")["candidate"]:
            raise ValueError("candidate differs from the native study receipt")
        if _score(root, "practice", candidate, "candidate", deadline, report) == 1:
            baseline = _score(root, "transfer", None, "baseline", deadline, report)
            trial = _score(root, "transfer", candidate, "candidate", deadline, report)
            if (baseline, trial) == (0, 1):
                destination, body = skill_artifact(lab, candidate)
                skill = (destination.name, body)
                normal = _score(root, "canary", None, "baseline", deadline, report, skill)
                loaded = _score(root, "canary", None, "candidate", deadline, report, skill)
                if (normal, loaded) == (0, 1):
                    report["status"] = "preliminary_gain"
        if list(lab.skill_root.glob("nara-learned-*")):
            raise RuntimeError("evaluation-only profile contains a published skill")
    finally:
        report["evaluation_seconds"] = time.monotonic() - started
        _write(root / "result.json", report)
        reset_nara_home_override(profile_token)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = {"prepare": prepare_inputs, "generate": generate, "evaluate": evaluate}
    parser.add_argument("phase", choices=commands)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--frozen-sha256")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.phase == "prepare":
        prepare_inputs(root)
        print(_sha(root / "frozen.json"))
    elif not args.frozen_sha256:
        parser.error("--frozen-sha256 from prepare is required for inference")
    else:
        commands[args.phase](root, args.frozen_sha256)


if __name__ == "__main__":
    main()
