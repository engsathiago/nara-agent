"""Verify Nara routing and real REA artifact Evidence for an owned APK-shaped ZIP."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import zipfile
from pathlib import Path
from typing import Any

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.reverse_lab import ReverseEngineeringLab
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService


ENTRIES = {
    "AndroidManifest.xml": b'<manifest package="org.nara.owned.fixture"/>\n',
    "assets/probe.txt": b"nara-owned-apk-archive\n",
}
MISSION_ID = "rea-owned-android-archive-v1"
CRITERION = "REA artifact graph reproduces the owned archive entries and hashes"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _fixture(root: Path) -> Path:
    path = root / "owned-archive.apk"
    with zipfile.ZipFile(path, "w") as archive:
        for name, content in ENTRIES.items():
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_STORED
            archive.writestr(info, content)
    return path


def _inspect(rea_cli: Path, target: Path, output: Path) -> dict[str, Any]:
    completed = subprocess.run(
        [str(rea_cli), "inspect-artifact", str(target), "--format", "json"],
        cwd=output.parent, capture_output=True, text=True, timeout=20, check=False,
    )
    output.write_text(completed.stdout, encoding="utf-8")
    if completed.returncode != 0:
        raise RuntimeError(f"REA inspect-artifact exited {completed.returncode}: {completed.stderr[-500:]}")
    try:
        evidence = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError("REA did not return JSON Evidence") from exc
    if not isinstance(evidence, dict):
        raise ValueError("REA Evidence must be a JSON object")
    return evidence


def _graph_proof(evidence: dict[str, Any], root_hash: str) -> str:
    subject = evidence.get("subject")
    result = evidence.get("normalized_result")
    if (evidence.get("predicate_type") != "rea.analysis"
            or evidence.get("operation") != "inspect_artifact"
            or not isinstance(subject, dict) or subject.get("format") != "apk"
            or subject.get("digest", {}).get("sha256") != root_hash
            or not isinstance(result, dict)):
        raise ValueError("REA Evidence is not bound to the owned APK-shaped archive")
    substeps = result.get("substeps")
    if (not isinstance(substeps, list) or len(substeps) != 1
            or not isinstance(substeps[0], dict)
            or substeps[0].get("operation") != "inventory_artifact"
            or substeps[0].get("status") != "completed"):
        raise ValueError("REA did not complete archive inventory")
    inventory = substeps[0].get("evidence", {}).get("normalized_result")
    if not isinstance(inventory, dict):
        raise ValueError("REA inventory Evidence is missing")
    manifest = inventory.get("manifest")
    if (not isinstance(manifest, dict)
            or manifest.get("root_sha256") != root_hash
            or manifest.get("root_format") != "apk"
            or inventory.get("coverage", {}).get("status") != "complete"
            or inventory.get("integrity_contradictions")):
        raise ValueError("REA archive graph has incomplete or contradictory coverage")
    raw_nodes = inventory.get("nodes")
    raw_occurrences = inventory.get("occurrences")
    if (not isinstance(raw_nodes, list) or len(raw_nodes) != len(ENTRIES) + 1
            or any(not isinstance(node, dict) or not isinstance(node.get("artifact_id"), str)
                   for node in raw_nodes)
            or not isinstance(raw_occurrences, list)
            or any(not isinstance(item, dict) or not isinstance(item.get("logical_path"), str)
                   for item in raw_occurrences)):
        raise ValueError("REA archive graph has malformed nodes or occurrences")
    nodes = {node["artifact_id"]: node for node in raw_nodes}
    occurrences = {item["logical_path"]: item for item in raw_occurrences}
    if (len(nodes) != len(raw_nodes) or len(occurrences) != len(raw_occurrences)
            or set(occurrences) != {".", *ENTRIES}):
        raise ValueError("REA archive entries differ from the frozen fixture")
    for name, content in ENTRIES.items():
        occurrence = occurrences[name]
        node = nodes.get(occurrence.get("artifact_id"), {})
        if occurrence.get("hash_status") != "verified" or node.get("sha256") != hashlib.sha256(content).hexdigest():
            raise ValueError(f"REA did not verify the hash of {name}")
    graph_hash = manifest.get("graph_sha256")
    if not isinstance(graph_hash, str) or len(graph_hash) != 64:
        raise ValueError("REA graph digest is missing")
    return graph_hash


def run_gate(root: Path, rea_cli: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {
        "gate": "REA read-only APK-shaped archive inventory",
        "status": "blocked",
        "scope": "container inventory only; Android manifest and DEX semantics untested",
    }
    target: Path | None = None
    try:
        version = subprocess.run([str(rea_cli), "--version"], capture_output=True,
                                 text=True, timeout=10, check=False)
        if version.returncode != 0 or version.stdout.strip() != "6.7.0":
            raise RuntimeError("REA CLI 6.7.0 unavailable")
        target = _fixture(root)
        target_hash = _sha256(target)
        result["target_sha256_before"] = target_hash
        routed = ReverseEngineeringLab(root / "reverse-lab.db").route(
            target, scope_statement="Nara-owned APK-shaped archive; read-only inventory",
            user_attested_authorized=True,
        )
        if routed["route"] != "rea_android_static" or routed["target_hash"] != target_hash:
            raise RuntimeError("Nara did not choose the Android static route for this archive")
        result["route"] = routed["route"]

        missions = MissionStore(root / "missions.db")
        missions.create(Mission(
            mission_id=MISSION_ID, objective="Inventory the owned APK-shaped archive with REA",
            completion_criteria=[CRITERION], runtime_version="rea-android-archive-v1",
        ), actor_id="fixture", idempotency_key="android-archive:create")
        missions.transition(MISSION_ID, "planned", idempotency_key="android-archive:planned")
        missions.transition(MISSION_ID, "running", idempotency_key="android-archive:running")
        receipts = ReceiptStore(missions)
        receipts.prepare(Receipt(
            receipt_id="rea-archive-inspection", mission_id=MISSION_ID,
            task_id="archive-inventory", intention="inspect owned archive without executing it",
            agent_id="rea-static-worker", tool="rea.inspect-artifact", target=str(target),
            idempotency_key="rea:owned-archive:inspect-v1",
        ))

        first_path = root / "rea-evidence-first.json"
        second_path = root / "rea-evidence-repeat.json"
        first = _inspect(rea_cli, target, first_path)
        second = _inspect(rea_cli, target, second_path)
        graph_hash = _graph_proof(first, target_hash)
        if _graph_proof(second, target_hash) != graph_hash:
            raise ValueError("fresh REA process produced a different archive graph")
        artifacts = ArtifactStore(missions, root / "artifacts")
        first_artifact = artifacts.put_file(
            MISSION_ID, first_path, producer_id="rea-static-worker", media_type="application/json")
        second_artifact = first_artifact
        if _sha256(second_path) != _sha256(first_path):
            second_artifact = artifacts.put_file(
                MISSION_ID, second_path, producer_id="rea-independent-verifier", media_type="application/json")
        artifact_ids = sorted({first_artifact.artifact_id, second_artifact.artifact_id})
        receipts.settle(
            MISSION_ID, "rea-archive-inspection", EffectStatus.CONFIRMED,
            observed_result={"archive_sha256": target_hash, "graph_sha256": graph_hash},
            artifact_ids=[first_artifact.artifact_id],
            verification_method="REA repeated inventory and entry SHA-256 comparison",
            verification_status=VerificationStatus.PASS,
            idempotency_key="android-archive:confirmed",
        )
        VerificationService(missions, artifacts).record(Verification(
            verification_id="verify-owned-archive", mission_id=MISSION_ID,
            criterion=CRITERION, verifier_id="rea-independent-verifier",
            executor_id="rea-static-worker", status=VerificationStatus.PASS,
            evidence_artifact_ids=artifact_ids,
            method="repeat REA inventory in a fresh process and compare root/entry hashes",
            explanation="all frozen archive entries and graph digest matched",
        ))
        missions.transition(MISSION_ID, "verifying", idempotency_key="android-archive:verifying")
        completed = missions.transition(MISSION_ID, "completed", idempotency_key="android-archive:completed")
        result.update(
            status="passed", rea_version="6.7.0", graph_sha256=graph_hash,
            mission_status=completed.status.value, receipt_status="confirmed",
            entry_count=len(ENTRIES), evidence_runs=2,
            artifact_ids=artifact_ids,
            event_count=len(missions.events(MISSION_ID)),
        )
        return result
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
        return result
    finally:
        if target is not None and target.exists():
            result["target_sha256_after"] = _sha256(target)
            if (result.get("target_sha256_before") is not None
                    and result["target_sha256_after"] != result["target_sha256_before"]):
                result.update(status="failed", reason="owned archive changed during inspection")
        (root / "result.json").write_text(
            json.dumps(result, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--rea-cli", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.root, args.rea_cli)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.root.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
