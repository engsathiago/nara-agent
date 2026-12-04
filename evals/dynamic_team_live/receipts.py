"""Archive a compact content-addressed receipt from an existing live run."""

import argparse
import hashlib
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from evals.dynamic_team_live.cases import CASES
from evals.dynamic_team_live import structured_v3


SUITES = {"legacy-v1": CASES, structured_v3.SUITE: structured_v3.CASES}
STRUCTURED_V3_SHA256 = "ebd289a987f13c77f957e119a32f21292c7e3010b98104ef5657edcbaeedb48a"


def _case_receipt(output, row):
    case_id = row["case_id"]
    case = {key: row[key] for key in ("case_id", "verified_team", "error_type",
                                      "exit_code", "timeout_seconds") if key in row}
    for arm in ("direct", "team"):
        record = {"grade": None}
        case[arm] = record
        path = output / case_id / (arm + ".json")
        if "error_type" in row:
            # A deadline may have interrupted the write. Preserve partial evidence
            # as a fingerprint only; neither side of the comparison is scored.
            if path.is_file():
                record["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            continue
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        if digest != row["evidence_sha256"][path.name]:
            raise ValueError(f"Evidence digest mismatch: {case_id}/{path.name}")
        data = json.loads(raw)
        record.update(sha256=digest, completed=data["completed"])
        if row["verified_team"] and data["completed"]:
            record["grade"] = {key: data["grade"][key] for key in ("score", "checks", "parseable")}
        for suffix in ("seconds", "tokens"):
            key = f"{arm}_{suffix}"
            if key in row:
                record[suffix] = row[key]
    return case


def export_receipt(output: Path, archive: Path) -> Path:
    raw = (output / "report.json").read_bytes()
    report = json.loads(raw)
    if report.get("kind") != "dynamic_team_live" or report.get("schema_version") != 1:
        raise ValueError("Unsupported dynamic_team_live report")
    suite = report.get("suite", "legacy-v1")
    if suite not in SUITES:
        raise ValueError("Unknown frozen benchmark suite")
    if suite == structured_v3.SUITE and (
            report.get("suite_source_sha256") != STRUCTURED_V3_SHA256
            or hashlib.sha256(Path(structured_v3.__file__).read_bytes()).hexdigest()
            != STRUCTURED_V3_SHA256):
        raise ValueError("Frozen benchmark suite source changed")
    if [row["case_id"] for row in report["cases"]] != [case["id"] for case in SUITES[suite]]:
        raise ValueError("Expected one report row for each frozen benchmark case, in order")
    receipt = {key: report[key] for key in ("status", "models", "case_timeout_seconds",
               "max_output_tokens", "ollama_no_think",
               "specialist_binding", "worker_input", "model", "worker_model",
               "suite", "suite_source_sha256") if key in report}
    receipt.update(kind="dynamic_team_live_receipt", schema_version=1,
                   report_sha256=hashlib.sha256(raw).hexdigest(),
                   cases=[_case_receipt(output, row) for row in report["cases"]])
    payload = (json.dumps(receipt, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    target = archive / (hashlib.sha256(payload).hexdigest() + ".json")
    archive.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=archive, delete=False) as stream:
        staging = Path(stream.name)
    try:
        staging.write_bytes(payload)
        os.replace(staging, target)
    finally:
        staging.unlink(missing_ok=True)
    return target


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True, help="existing benchmark directory")
    parser.add_argument("--receipt-dir", type=Path, required=True)
    args = parser.parse_args()
    print(export_receipt(args.output, args.receipt_dir))


if __name__ == "__main__":
    main()
