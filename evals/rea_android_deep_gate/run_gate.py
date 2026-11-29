"""Verify REA/JADX manifest decoding and DEX method decompilation on ApiDemos."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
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


APK_SHA256 = "a9eecf37b26cd084855c530db81c2bb1b91f4c1b095a04f47aa7c20e2791f686"
JAR_SHA256 = "6e5eacf500b64292bfb73c49797c1958f6ee44646e43e868039ae7feb573ff75"
REA_VERSION = "6.4.0"
CLASS = "io.appium.android.apis.ApiDemos"
METHOD = "activityIntent"
MISSION_ID = "rea-apidemos-android-deep-v1"
CRITERION = "REA decodes binary Android manifest and decompiles a DEX method reproducibly"


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _validate_apk(apk: Path) -> None:
    if apk.suffix.lower() != ".apk" or not apk.is_file() or _sha256(apk) != APK_SHA256:
        raise ValueError("Expected the pinned Appium ApiDemos v6.0.18 debug APK")
    with zipfile.ZipFile(apk) as archive:
        names = set(archive.namelist())
        if not {"AndroidManifest.xml", "classes.dex", "resources.arsc"} <= names:
            raise ValueError("APK lacks Android manifest, DEX or resources")
        manifest = archive.read("AndroidManifest.xml")
        dex = archive.read("classes.dex")
        if manifest[:4] != b"\x03\x00\x08\x00" or not dex.startswith(b"dex\n"):
            raise ValueError("APK lacks binary Android manifest or DEX header")


def _run(rea_cli: Path, jar: Path, apk: Path, operation: str, output: Path) -> dict[str, Any]:
    args = [str(rea_cli), operation, str(apk)]
    if operation != "inspect-android-package":
        args.append(CLASS)
    if operation == "inspect-android-method":
        args.append(METHOD)
    args += ["--format", "json"]
    environment = dict(os.environ, REA_JADX_MCP_JAR=str(jar))
    completed = subprocess.run(args, cwd=output.parent, env=environment,
                               capture_output=True, text=True, timeout=120, check=False)
    output.write_text(completed.stdout, encoding="utf-8")
    if completed.returncode:
        raise RuntimeError(f"REA {operation} exited {completed.returncode}: {completed.stderr[-500:]}")
    try:
        evidence = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError(f"REA {operation} returned no JSON Evidence") from exc
    if not isinstance(evidence, dict):
        raise ValueError(f"REA {operation} returned malformed Evidence")
    return evidence


def _proof(evidence: dict[str, Any], operation: str) -> dict[str, Any]:
    subject = evidence.get("subject")
    provider = evidence.get("provider")
    result = evidence.get("normalized_result")
    if (evidence.get("predicate_type") != "rea.analysis"
            or evidence.get("operation") != operation
            or not isinstance(subject, dict)
            or subject.get("digest", {}).get("sha256") != APK_SHA256
            or subject.get("format") != "apk"
            or not isinstance(provider, dict) or provider.get("id") != "jadx"
            or provider.get("version") != "0.7.1"
            or not isinstance(result, dict)
            or result.get("engine", {}).get("artifact_sha256") != JAR_SHA256):
        raise ValueError(f"REA {operation} Evidence is not bound to the pinned APK and provider")
    if operation == "inspect_android_package":
        manifest = result.get("manifest")
        if (result.get("package_name") != "io.appium.android.apis"
                or result.get("version_name") != "6.0.18"
                or not isinstance(result.get("class_count"), int)
                or result["class_count"] < 1
                or not isinstance(manifest, dict) or manifest.get("status") != "complete"
                or "<manifest" not in manifest.get("text", "")
                or 'package="io.appium.android.apis"' not in manifest.get("text", "")):
            raise ValueError("REA did not decode the expected Android manifest")
        return {"package": result["package_name"], "classes": result["class_count"],
                "manifest_sha256": hashlib.sha256(manifest["text"].encode()).hexdigest()}
    if result.get("class_name") != CLASS:
        raise ValueError("REA did not inspect the requested DEX class")
    if operation == "inspect_android_class":
        methods = result.get("methods")
        if not isinstance(methods, list) or not any(method.get("name") == METHOD for method in methods):
            raise ValueError("REA did not find the requested DEX method")
        return {"class": CLASS, "method": METHOD, "method_count": len(methods)}
    source = result.get("source")
    if (result.get("method", {}).get("name") != METHOD
            or result.get("body_status") != "available"
            or result.get("fell_back") is not False
            or result.get("representation") != "java"
            or not isinstance(source, dict) or source.get("status") != "complete"
            or "setClassName(pkg, componentName)" not in source.get("text", "")):
        raise ValueError("REA did not decompile the expected DEX method body")
    return {"class": CLASS, "method": METHOD,
            "source_sha256": hashlib.sha256(source["text"].encode()).hexdigest()}


def run_gate(root: Path, rea_cli: Path, jar: Path, apk: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {"gate": "REA Android static manifest and DEX", "status": "blocked",
                              "scope": "Appium ApiDemos debug APK only; static evidence, no runtime or signature claim"}
    try:
        rea_cli, jar, apk = rea_cli.resolve(), jar.resolve(), apk.resolve()
        version = subprocess.run([str(rea_cli), "--version"], capture_output=True,
                                 text=True, timeout=10, check=False)
        if version.returncode or version.stdout.strip() != REA_VERSION:
            raise RuntimeError(f"REA CLI {REA_VERSION} unavailable")
        if not jar.is_file() or _sha256(jar) != JAR_SHA256:
            raise ValueError("Pinned jadx-headless-mcp v0.7.1 JAR unavailable or changed")
        _validate_apk(apk)
        result["target_sha256_before"] = APK_SHA256
        routed = ReverseEngineeringLab(root / "reverse-lab.db").route(
            apk, scope_statement="Public Appium ApiDemos fixture; read-only static analysis",
            user_attested_authorized=True,
        )
        if routed["route"] != "rea_android_static" or routed["target_hash"] != APK_SHA256:
            raise ValueError("Nara did not route the pinned APK to REA static analysis")
        result["route"] = routed["route"]
        missions = MissionStore(root / "missions.db")
        missions.create(Mission(mission_id=MISSION_ID, objective="Analyze ApiDemos manifest and DEX with REA",
                                completion_criteria=[CRITERION], runtime_version="rea-android-deep-v1"),
                        actor_id="fixture", idempotency_key="android-deep:create")
        missions.transition(MISSION_ID, "planned", idempotency_key="android-deep:planned")
        missions.transition(MISSION_ID, "running", idempotency_key="android-deep:running")
        receipts = ReceiptStore(missions)
        receipts.prepare(Receipt(receipt_id="rea-android-static", mission_id=MISSION_ID,
                                 task_id="android-static", intention="decode manifest and DEX without execution",
                                 agent_id="rea-static-worker", tool="rea.inspect-android-*", target=str(apk),
                                 idempotency_key="rea:apidemos:android-deep-v1"))
        operations = [("inspect-android-package", "inspect_android_package"),
                      ("inspect-android-class", "inspect_android_class"),
                      ("inspect-android-method", "inspect_android_method")]
        artifacts = ArtifactStore(missions, root / "artifacts")
        proof: dict[str, Any] = {}
        artifact_ids: list[str] = []
        for command, operation in operations:
            observations = []
            for index in (1, 2):
                output = root / f"{command}-{index}.json"
                evidence = _run(rea_cli, jar, apk, command, output)
                observations.append(_proof(evidence, operation))
                artifact = artifacts.put_file(MISSION_ID, output, producer_id="rea-static-worker",
                                              media_type="application/json")
                artifact_ids.append(artifact.artifact_id)
            if observations[0] != observations[1]:
                raise ValueError(f"Fresh REA processes disagreed on {operation}")
            proof[operation] = observations[0]
        artifact_ids = sorted(set(artifact_ids))
        receipts.settle(MISSION_ID, "rea-android-static", EffectStatus.CONFIRMED,
                        observed_result=proof, artifact_ids=artifact_ids,
                        verification_method="two fresh REA/JADX processes per Android operation",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="android-deep:confirmed")
        VerificationService(missions, artifacts).record(Verification(
            verification_id="verify-android-deep", mission_id=MISSION_ID,
            criterion=CRITERION, verifier_id="rea-independent-verifier",
            executor_id="rea-static-worker", status=VerificationStatus.PASS,
            evidence_artifact_ids=artifact_ids,
            method="compare decoded manifest and DEX source hashes across fresh processes",
            explanation="pinned APK, provider and semantic observations agreed"))
        missions.transition(MISSION_ID, "verifying", idempotency_key="android-deep:verifying")
        completed = missions.transition(MISSION_ID, "completed", idempotency_key="android-deep:completed")
        result.update(status="passed", rea_version=REA_VERSION, provider_version="0.7.1",
                      mission_status=completed.status.value, receipt_status="confirmed",
                      evidence_runs=6, artifact_ids=artifact_ids, proof=proof)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired, zipfile.BadZipFile) as exc:
        result["reason"] = str(exc)
    finally:
        if apk.exists() and apk.is_file():
            result["target_sha256_after"] = _sha256(apk)
            if result.get("target_sha256_before") and result["target_sha256_after"] != result["target_sha256_before"]:
                result.update(status="failed", reason="APK changed during static analysis")
        (root / "result.json").write_text(json.dumps(result, indent=2, sort_keys=True) + "\n",
                                          encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--rea-cli", type=Path, required=True)
    parser.add_argument("--jadx-jar", type=Path, required=True)
    parser.add_argument("--apk", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.root, args.rea_cli, args.jadx_jar, args.apk)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.root.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
