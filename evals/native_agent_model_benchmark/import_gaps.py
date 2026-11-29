"""Import audited native benchmark failures into an isolated competence profile.

This is an explicit, offline import. It never edits the active Nara profile,
starts a study, or treats an unscored attempt as a measured failure.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from io import BytesIO
import json
import os
from pathlib import Path
import zipfile

from evals.native_agent_model_benchmark.cases import CASES, validate_cases
from evals.native_agent_model_benchmark.run import EVIDENCE_FILES, audit_case, digest
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.competence import CompetenceRegistry
from plugins.mission_control.contracts import Mission
from plugins.mission_control.store import MissionStore


CATEGORY = "native.zip_manifest"
MISSION_ID = "native-benchmark-zip-manifest-import"
MAX_EVIDENCE_BYTES = 20_000_000


def _json(path: Path) -> dict:
    value = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(value, dict):
        raise ValueError(f"expected JSON object: {path}")
    return value


def _expected_slots(protocol: dict, root: Path):
    models, cases = protocol["models"], protocol["cases"]
    for model_index, model in enumerate(models):
        for repeat in range(1, protocol["repeats"] + 1):
            for case_index, case in enumerate(cases):
                folder = root / f"model-{model_index:02d}" / f"repeat-{repeat:02d}" / f"case-{case_index:02d}"
                yield folder, model, repeat, case


def audit_failures(root: Path) -> dict[tuple[str, str], list[tuple[Path, dict]]]:
    """Re-audit every scored row; refuse imported claims inconsistent with disk evidence."""
    root = Path(root).resolve()
    protocol = _json(root / "protocol.json")
    summary = _json(root / "summary.json")
    if (protocol.get("schema_version") != 1 or protocol.get("task_family") != "zip-manifest"
            or protocol.get("cases") != validate_cases(CASES)
            or not isinstance(protocol.get("models"), list) or not protocol["models"]
            or not isinstance(protocol.get("repeats"), int) or not 1 <= protocol["repeats"] <= 3
            or not (protocol.get("calibration") or {}).get("passed")
            or summary.get("protocol_sha256") != digest(root / "protocol.json")):
        raise ValueError("benchmark protocol or summary does not match the frozen ZIP cohort")
    slots = list(_expected_slots(protocol, root))
    rows = summary.get("results")
    if not isinstance(rows, list) or len(rows) != len(slots):
        raise ValueError("summary does not contain exactly one row per model/case/repeat")
    failures: dict[tuple[str, str], list[tuple[Path, dict]]] = defaultdict(list)
    for row, (folder, model, repeat, case) in zip(rows, slots, strict=True):
        if not isinstance(row, dict) or any(row.get(key) != value for key, value in (
                ("case_id", case["case_id"]), ("model", model["name"]),
                ("model_digest", model["digest"]), ("repeat", repeat))):
            raise ValueError("summary row does not match its frozen model/case/repeat slot")
        if row.get("status") != "scored":
            continue  # Timeout, missing receipt and inconsistent evidence are not measured failures.
        request = _json(folder / "request.json")
        if any(request.get(key) != value for key, value in (
                ("case", case), ("model", model["name"]),
                ("model_digest", model["digest"]), ("repeat", repeat))):
            raise ValueError("case request differs from the frozen protocol")
        worker = _json(folder / "worker-result.json")
        recomputed = audit_case(folder, request, worker,
                                elapsed_seconds=row["elapsed_seconds"],
                                process_exit_code=row["process_exit_code"])
        if recomputed != row:
            raise ValueError(f"audited evidence changed or summary was edited: {folder}")
        if row["native_score"] < 1.0:
            failures[(case["case_id"], model["name"])].append((folder, row))
    return dict(failures)


def _evidence_bundle(root: Path, case_id: str, model: str,
                     attempts: list[tuple[Path, dict]]) -> bytes:
    """Freeze the audited receipt and its source files for later inspection."""
    payload = {"category": CATEGORY, "case_id": case_id, "model": model,
               "protocol_sha256": digest(root / "protocol.json"),
               "summary_sha256": digest(root / "summary.json"),
               "audited_rows": [row for _, row in attempts]}
    content = BytesIO()
    size = 0
    with zipfile.ZipFile(content, "w", zipfile.ZIP_DEFLATED) as archive:
        files = [("protocol.json", root / "protocol.json"),
                 ("summary.json", root / "summary.json")]
        for folder, row in attempts:
            prefix = f"repeat-{row['repeat']:02d}/"
            files.extend((prefix + name, folder / name) for name in EVIDENCE_FILES
                         if (folder / name).is_file())
        for name, path in files:
            data = path.read_bytes()
            size += len(data)
            if size > MAX_EVIDENCE_BYTES:
                raise ValueError("audited evidence bundle exceeds 20 MB")
            archive.writestr(name, data)
        archive.writestr("import-receipt.json", json.dumps(payload, sort_keys=True).encode())
    return content.getvalue()


def import_gaps(root: Path) -> dict:
    root = Path(root).resolve()
    profile = root / "competence-profile"
    active_profiles = {(Path.home() / ".nara").resolve()}
    if os.environ.get("NARA_HOME"):
        active_profiles.add(Path(os.environ["NARA_HOME"]).expanduser().resolve())
    if any(profile == active or active in profile.parents for active in active_profiles):
        raise ValueError("refusing to write into the active Nara profile")
    failures = audit_failures(root)  # finish all validation before any profile write
    data = profile / "plugin-data" / "mission-control"
    registry = CompetenceRegistry(data / "competence.db")
    missions = MissionStore(data / "missions.db")
    artifacts = ArtifactStore(missions, data / "artifacts")
    imported, existing = [], []
    if failures and missions.get(MISSION_ID) is None:
        missions.create(Mission(mission_id=MISSION_ID,
            objective="Archive audited native ZIP benchmark failures",
            completion_criteria=["Keep evidence inspectable; do not claim learned competence"]),
            actor_id="native-benchmark-import")
    known = {(gap["source_mission_id"], gap["source_task_id"], gap["diagnosis"]): gap
             for gap in registry.gaps()}
    for (case_id, model), attempts in sorted(failures.items()):
        task_id = f"{case_id}:{model}"
        diagnosis = f"Audited native ZIP completion failed for case {case_id} with model {model}."
        signature = (MISSION_ID, task_id, diagnosis)
        if signature in known:
            existing.append(known[signature]["gap_id"])
            continue
        evidence = artifacts.put_bytes(MISSION_ID, _evidence_bundle(root, case_id, model, attempts),
            producer_id="native-benchmark-import", media_type="application/zip",
            metadata={"case_id": case_id, "model": model, "audited_failures": len(attempts)})
        gap = registry.record_gap(CATEGORY, f"ZIP manifest: {case_id} on {model}", diagnosis,
            impact=3, source_mission_id=MISSION_ID, source_task_id=task_id,
            evidence_artifact_ids=[evidence.artifact_id])
        imported.append(gap["gap_id"])
    return {"profile": str(profile), "category": CATEGORY, "imported_gap_ids": imported,
            "existing_gap_ids": existing, "open_gaps": len(registry.gaps("open")),
            "study_started": False, "skills_activated": False}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--benchmark", type=Path, required=True,
                        help="completed native benchmark output containing protocol.json and summary.json")
    args = parser.parse_args()
    print(json.dumps(import_gaps(args.benchmark), ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
