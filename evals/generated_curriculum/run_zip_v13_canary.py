"""One fresh, evaluation-only canary for the frozen v12 ZIP candidate."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import time
from urllib.request import urlopen
import warnings

from nara_constants import reset_nara_home_override, set_nara_home_override
from plugins.mission_control.learning_cli import open_learning_lab
from plugins.mission_control.learning_deployment import skill_artifact
from plugins.mission_control.learning_failure import EvaluationFailure
from plugins.mission_control.study_oracle_zip import build_archive, reference_manifest

from evals.generated_curriculum import run_zip_v12 as v12
from evals.generated_curriculum import run_zip_v9 as base


PANEL = Path(__file__).with_name("zip_metadata_v13_canary.json")
BUDGET = {**v12.EXECUTOR_BUDGET, "calls": 12, "total_request_bytes": 400000,
          "seconds": 300}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _prior(prior_root: Path):
    candidate_record = _read(prior_root / "candidate.json")
    result = _read(prior_root / "result.json")
    scores = [(row.get("split"), row.get("arm"), row.get("score"))
              for row in result.get("observations", [])[:3]]
    if scores != [("practice", "candidate", 1.0), ("transfer", "baseline", 0.0),
                  ("transfer", "candidate", 1.0)]:
        raise ValueError("v12 practice and transfer evidence do not support this canary")
    if _sha(prior_root / "generation.stdout") != candidate_record["candidate_receipt_sha256"]:
        raise ValueError("v12 candidate receipt changed")
    token = set_nara_home_override(prior_root / "profile")
    try:
        lab = open_learning_lab()
        candidate = lab.load(candidate_record["candidate_id"])
        if json.loads(json.dumps(candidate.to_dict())) != _read(prior_root / "generation.stdout")["candidate"]:
            raise ValueError("stored candidate differs from v12 receipt")
        destination, body = skill_artifact(lab, candidate)
    finally:
        reset_nara_home_override(token)
    return candidate_record, destination.name, body


def prepare(root: Path, prior_root: Path) -> str:
    if root.exists():
        raise ValueError("v13 run root must not already exist")
    candidate, skill_name, skill_body = _prior(prior_root)
    case = _read(PANEL)["canary"]
    root.mkdir(mode=0o700)
    with warnings.catch_warnings():
        warnings.filterwarnings("ignore", message="Duplicate name:", category=UserWarning)
        archive = build_archive(root / "canary.zip", case["members"])
    if reference_manifest(archive) != case["expected"]:
        raise ValueError("v13 canary answer differs from the native ZIP oracle")
    (root / "protocol").mkdir()
    original = prior_root / "protocol" / "canary.py"
    source = original.read_text(encoding="utf-8")
    previous = str(prior_root / "meter_endpoint.txt")
    if source.count(previous) != 1:
        raise ValueError("v12 evaluator endpoint expression changed")
    evaluator = root / "protocol" / "canary.py"
    evaluator.write_text(source.replace(previous, str(root / "meter_endpoint.txt")), encoding="utf-8")
    frozen = {
        "schema_version": 1,
        "prior_root": str(prior_root),
        "prior_frozen_sha256": _sha(prior_root / "frozen.json"),
        "prior_result_sha256": _sha(prior_root / "result.json"),
        "candidate_receipt_sha256": _sha(prior_root / "generation.stdout"),
        "candidate_id": candidate["candidate_id"],
        "skill_name": skill_name,
        "skill_sha256": hashlib.sha256(skill_body).hexdigest(),
        "panel_sha256": _sha(PANEL),
        "archive_sha256": _sha(archive),
        "evaluators": {"canary": _sha(evaluator)},
        "model": v12.TEACHER,
        "model_digest": base.MODEL_HASH,
        "budget": BUDGET,
        "evaluation_only": True,
    }
    _write(root / "frozen.json", frozen)
    return _sha(root / "frozen.json")


def evaluate(root: Path, frozen_sha256: str) -> dict:
    base._require_hash(root / "frozen.json", frozen_sha256)
    frozen = _read(root / "frozen.json")
    if frozen["model"] != v12.TEACHER or frozen["budget"] != BUDGET:
        raise ValueError("v13 route or call budget changed")
    with urlopen("http://127.0.0.1:11434/api/tags", timeout=4) as response:
        models = json.load(response)["models"]
    if not any(row.get("name") == frozen["model"] and row.get("digest") == frozen["model_digest"]
               for row in models):
        raise ValueError("v13 Cloud model digest differs from frozen route")
    prior_root = Path(frozen["prior_root"])
    for path, digest in ((PANEL, frozen["panel_sha256"]),
                         (root / "canary.zip", frozen["archive_sha256"]),
                         (root / "protocol" / "canary.py", frozen["evaluators"]["canary"]),
                         (prior_root / "frozen.json", frozen["prior_frozen_sha256"]),
                         (prior_root / "result.json", frozen["prior_result_sha256"]),
                         (prior_root / "generation.stdout", frozen["candidate_receipt_sha256"])):
        base._require_hash(path, digest)
    candidate, skill_name, skill_body = _prior(prior_root)
    if (candidate["candidate_id"] != frozen["candidate_id"]
            or skill_name != frozen["skill_name"]
            or hashlib.sha256(skill_body).hexdigest() != frozen["skill_sha256"]):
        raise ValueError("v12 candidate or skill changed")
    if (root / "evaluation.started").exists():
        raise ValueError("v13 canary already started")
    base.PANEL = PANEL
    report = {"evaluation_only": True, "status": "unscored", "observations": []}
    (root / "evaluation.started").touch(exist_ok=False)
    meter = v12.Meter(frozen["budget"])
    token = set_nara_home_override(prior_root / "profile")
    try:
        with meter:
            (root / "meter_endpoint.txt").write_text(meter.endpoint, encoding="ascii")
            try:
                deadline = time.monotonic() + frozen["budget"]["seconds"]
                skill = skill_name, skill_body
                baseline = base._score(root, "canary", None, "baseline", deadline, report, skill)
                trial = base._score(root, "canary", None, "candidate", deadline, report, skill)
                report["status"] = "preliminary_gain" if (baseline, trial) == (0, 1) else "no_gain"
            except EvaluationFailure as error:
                report["failure_kind"] = error.evidence.get("failure_kind", "evaluation_failure")
            finally:
                (root / "meter_endpoint.txt").unlink(missing_ok=True)
    finally:
        reset_nara_home_override(token)
        report["meter_valid"] = meter.valid()
        _write(root / "cloud_usage.json", meter.receipt())
        if not report["meter_valid"]:
            report["status"] = "unscored"
        _write(root / "result.json", report)
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "evaluate"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--prior-root", type=Path)
    parser.add_argument("--frozen-sha256")
    args = parser.parse_args()
    root = args.root.expanduser().resolve()
    if args.phase == "prepare":
        if args.prior_root is None:
            parser.error("prepare requires --prior-root")
        print(prepare(root, args.prior_root.expanduser().resolve()))
    elif not args.frozen_sha256:
        parser.error("evaluate requires --frozen-sha256 from prepare")
    else:
        result = evaluate(root, args.frozen_sha256)
        print(json.dumps({"status": result["status"], "observations": [
            {key: row.get(key) for key in ("split", "arm", "score")}
            for row in result["observations"]]}))


if __name__ == "__main__":
    main()
