"""Behavioral tests for the profile archive CI guard."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


SCRIPT = (
    Path(__file__).resolve().parents[2]
    / "scripts"
    / "ci"
    / "check_profile_archive_boundary.py"
)


def _run(root: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--root", str(root)],
        capture_output=True,
        text=True,
        check=False,
    )


def test_clean_root_passes(tmp_path):
    result = _run(tmp_path)

    assert result.returncode == 0
    assert "No profile export archives" in result.stdout


def test_root_profile_archive_fails_without_printing_contents(tmp_path):
    default_archive = tmp_path / "default.tar.gz"
    alternate_archive = tmp_path / "backup.TGZ"
    default_archive.write_bytes(b"profile webhook secret must never be printed")
    alternate_archive.write_bytes(b"another archive")

    result = _run(tmp_path)

    assert result.returncode == 1
    assert "default.tar.gz" in result.stdout
    assert "backup.TGZ" in result.stdout
    assert "profile webhook secret" not in result.stdout
    assert "another archive" not in result.stdout


def test_nested_profile_archive_is_also_rejected(tmp_path):
    nested = tmp_path / "fixtures"
    nested.mkdir()
    (nested / "fixture.tar.gz").write_bytes(b"test fixture")

    result = _run(tmp_path)

    assert result.returncode == 1
    assert "fixtures/fixture.tar.gz" in result.stdout


def test_generated_build_and_dependency_archives_are_outside_source_boundary(tmp_path):
    # These paths are excluded by both .gitignore and .dockerignore; dependency
    # archives inside them are not profile exports in the publishable source.
    for relative in (
        ".build/runtime/dateutil-zoneinfo.tar.gz",
        ".cache/packager/7zip-darwin-arm64.tar.gz",
        "apps/desktop/build/agent-payload/vendor.tar.gz",
        "apps/desktop/release/Nara.app/Contents/vendor.tar.gz",
    ):
        path = tmp_path / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"generated dependency")

    clean = _run(tmp_path)
    assert clean.returncode == 0, clean.stdout

    source_archive = tmp_path / "apps/desktop/src/profile-export.tar.gz"
    source_archive.parent.mkdir(parents=True, exist_ok=True)
    source_archive.write_bytes(b"profile export")
    rejected = _run(tmp_path)
    assert rejected.returncode == 1
    assert "apps/desktop/src/profile-export.tar.gz" in rejected.stdout
