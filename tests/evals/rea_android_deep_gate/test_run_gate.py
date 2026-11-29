"""The Android deep gate cannot promote APK-shaped ZIPs or unbound Evidence."""

from __future__ import annotations

import hashlib
import zipfile
from pathlib import Path

import pytest

from evals.rea_android_deep_gate import run_gate as gate


pytestmark = pytest.mark.platforms("posix")


def test_apk_shaped_zip_fails_closed_even_when_its_hash_is_pinned(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = tmp_path / "fake.apk"
    with zipfile.ZipFile(fake, "w") as archive:
        archive.writestr("AndroidManifest.xml", '<manifest package="fake"/>')
        archive.writestr("classes.dex", b"not a dex")
        archive.writestr("resources.arsc", b"not resources")
    monkeypatch.setattr(gate, "APK_SHA256", hashlib.sha256(fake.read_bytes()).hexdigest())

    with pytest.raises(ValueError, match="binary Android manifest or DEX"):
        gate._validate_apk(fake)


def test_method_evidence_without_decompiled_body_fails_closed() -> None:
    evidence = {
        "predicate_type": "rea.analysis", "operation": "inspect_android_method",
        "subject": {"format": "apk", "digest": {"sha256": gate.APK_SHA256}},
        "provider": {"id": "jadx", "version": "0.7.1"},
        "normalized_result": {
            "engine": {"artifact_sha256": gate.JAR_SHA256}, "class_name": gate.CLASS,
            "method": {"name": gate.METHOD}, "body_status": "unavailable",
            "fell_back": True, "representation": "java",
            "source": {"status": "complete", "text": "setClassName(pkg, componentName)"},
        },
    }

    with pytest.raises(ValueError, match="did not decompile"):
        gate._proof(evidence, "inspect_android_method")


def test_missing_provider_blocks_without_creating_a_completed_mission(tmp_path: Path) -> None:
    rea = tmp_path / "rea"
    rea.write_text("#!/bin/sh\necho 6.4.0\n", encoding="utf-8")
    rea.chmod(0o755)

    result = gate.run_gate(tmp_path / "gate", rea, tmp_path / "missing.jar", tmp_path / "missing.apk")

    assert result["status"] == "blocked"
    assert "JAR unavailable" in result["reason"]
    assert "mission_status" not in result
    assert (tmp_path / "gate" / "result.json").is_file()
