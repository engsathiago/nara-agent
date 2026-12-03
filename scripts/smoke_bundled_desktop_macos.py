#!/usr/bin/env python3
"""Start a bundled macOS Desktop in a private profile and verify its gateway.

The Desktop deliberately detaches its gateway. This smoke owns and reaps only
the gateway process group whose launch command contains its private profile.
"""

import argparse
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def _processes():
    result = subprocess.run(
        ["ps", "-axo", "pid=,ppid=,pgid=,command="], capture_output=True, text=True, check=True,
        timeout=5,
    )
    rows = []
    for line in result.stdout.splitlines():
        fields = line.strip().split(maxsplit=3)
        if len(fields) == 4 and all(field.isdigit() for field in fields[:3]):
            rows.append((int(fields[0]), int(fields[1]), int(fields[2]), fields[3]))
    return rows


def _owned_wrappers(rows, profile, bundle):
    return [pid for pid, _parent, _group, command in rows
            if "osascript -l JavaScript" in command
            and str(profile) in command and str(bundle) in command
            and "gateway run --quiet" in command]


def _gateway_children(rows, wrapper, bundle):
    return [pid for pid, parent, _group, command in rows
            if parent == wrapper and str(bundle) in command
            and "nara_cli.main" in command and "gateway run --quiet" in command]


def _listening_ports(pid):
    result = subprocess.run(
        ["lsof", "-nP", "-a", "-p", str(pid), "-iTCP", "-sTCP:LISTEN"],
        capture_output=True, text=True, check=False, timeout=3,
    )
    return {int(port) for port in re.findall(r"127\.0\.0\.1:(\d+)\s+\(LISTEN\)", result.stdout)}


def _health(port, expected_commit):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as response:
            if response.status != 200:
                return None
            data = json.load(response)
    except (OSError, ValueError, URLError):
        return None
    if not isinstance(data, dict):
        return None
    commit = data.get("commit")
    if (data.get("ok") is not True or not isinstance(commit, str)
            or not re.fullmatch(r"[0-9a-f]{40}", commit)
            or expected_commit and commit != expected_commit):
        return None
    return {"port": port, "commit": commit, "display_version": data.get("displayVersion")}


def _office_mission(port, token, mission_id, status):
    request = Request(f"http://127.0.0.1:{port}/api/plugins/mission-control/state",
                      headers={"X-Nara-Session-Token": token})
    try:
        with urlopen(request, timeout=4) as response:
            if response.status != 200:
                raise RuntimeError("Bundled Office projection is unavailable")
            data = json.loads(response.read(1048577))
    except (OSError, ValueError, URLError) as exc:
        raise RuntimeError("Bundled Office projection is unavailable") from exc
    if not isinstance(data, dict) or data.get("authority") != "mission_control":
        raise RuntimeError("Bundled Office did not return the canonical mission projection")
    rows = data.get("missions")
    matching = [row for row in rows if isinstance(row, dict) and row.get("mission_id") == mission_id] if isinstance(rows, list) else []
    if len(matching) != 1 or matching[0].get("status") != status:
        raise RuntimeError("Bundled Office did not observe the CLI mission state")


def _office_requires_token(port):
    try:
        with urlopen(f"http://127.0.0.1:{port}/api/plugins/mission-control/state", timeout=4):
            pass
    except HTTPError as exc:
        if exc.code == 401:
            return
    raise RuntimeError("Bundled Office accepted an unauthenticated projection request")


def _mission_cli(bundle, env, *args):
    launcher = bundle / "Contents" / "Resources" / "agent-payload" / "bin" / "nara"
    if not launcher.is_file():
        raise RuntimeError("Bundled Nara CLI is missing")
    result = subprocess.run([str(launcher), "mission", *args], env=env, capture_output=True,
                            text=True, timeout=20, check=False)
    if result.returncode:
        raise RuntimeError("Bundled Nara CLI mission operation failed")
    try:
        return json.loads(result.stdout)
    except ValueError as exc:
        raise RuntimeError("Bundled Nara CLI returned an invalid mission record") from exc


def _owned_gateway_groups(rows, profile, bundle, seen_groups):
    wrappers = set(_owned_wrappers(rows, profile, bundle))
    return {group for pid, _parent, group, command in rows
            if pid in wrappers or (group in seen_groups and str(bundle) in command
                                   and "nara_cli.main" in command and "gateway run --quiet" in command)}


def _signal_owned_gateways(profile, bundle, seen_groups, signum):
    for pid in _owned_gateway_groups(_processes(), profile, bundle, seen_groups):
        try:
            os.killpg(pid, signum)  # windows-footgun: ok — main() gates this smoke to macOS
        except ProcessLookupError:
            pass


def _remove_profile(profile):
    for _ in range(20):
        try:
            shutil.rmtree(profile)
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.2)
    raise RuntimeError(f"Test profile could not be removed: {profile}")


def _healthy_gateway(rows, profile, bundle, expected_commit):
    for wrapper in _owned_wrappers(rows, profile, bundle):
        for child in _gateway_children(rows, wrapper, bundle):
            for port in _listening_ports(child):
                if health := _health(port, expected_commit):
                    return {"ok": True, **health, "gateway_pid": child}
    return None


def smoke(app, expected_commit, timeout):
    bundle = app.resolve()
    executable = bundle / "Contents" / "MacOS" / bundle.stem
    if not bundle.is_dir() or not executable.is_file():
        raise ValueError("Pass the extracted bundled .app directory")
    profile = Path(tempfile.mkdtemp(prefix="nara-bundled-smoke-"))
    (profile / "home").mkdir()
    (profile / "nara").mkdir()
    env = os.environ.copy()
    token = secrets.token_urlsafe(32)
    env.update(HOME=str(profile / "home"), NARA_HOME=str(profile / "nara"),
               NARA_DASHBOARD_SESSION_TOKEN=token)
    app_process = None
    seen_groups = set()
    try:
        with (profile / "desktop.log").open("wb") as log:
            app_process = subprocess.Popen(
                [str(executable)], env=env, stdout=log, stderr=subprocess.STDOUT,
                start_new_session=True,
            )
            deadline = time.monotonic() + timeout
            while time.monotonic() < deadline:
                if app_process.poll() is not None:
                    raise RuntimeError("Bundled Desktop exited before its gateway became healthy")
                rows = _processes()
                wrappers = set(_owned_wrappers(rows, profile, bundle))
                seen_groups.update(group for pid, _parent, group, _command in rows if pid in wrappers)
                if healthy := _healthy_gateway(rows, profile, bundle, expected_commit):
                    _office_requires_token(healthy["port"])
                    mission_id = "bundle-smoke-" + secrets.token_hex(8)
                    created = _mission_cli(bundle, env, "create", "Bundled Desktop Office smoke",
                                           "--criterion", "Office projection visible", "--mission-id", mission_id)
                    if created.get("mission_id") != mission_id or created.get("status") != "draft":
                        raise RuntimeError("Bundled Nara CLI did not create the draft mission")
                    _office_mission(healthy["port"], token, mission_id, "draft")
                    planned = _mission_cli(bundle, env, "transition", mission_id, "planned", "--actor", "smoke")
                    if planned.get("status") != "planned":
                        raise RuntimeError("Bundled Nara CLI did not transition the mission")
                    _office_mission(healthy["port"], token, mission_id, "planned")
                    return {**healthy, "office_auth_required": True, "office_mission_visible": True,
                            "office_transition_visible": True}
                time.sleep(0.5)
            raise TimeoutError("Bundled Desktop gateway did not pass its health probe")
    finally:
        if app_process is not None and app_process.poll() is None:
            app_process.terminate()
            try:
                app_process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                app_process.kill()
                app_process.wait(timeout=5)
        _signal_owned_gateways(profile, bundle, seen_groups, signal.SIGTERM)
        for _ in range(20):
            if not _owned_gateway_groups(_processes(), profile, bundle, seen_groups):
                break
            time.sleep(0.2)
        _signal_owned_gateways(profile, bundle, seen_groups, getattr(signal, "SIGKILL", signal.SIGTERM))
        if _owned_gateway_groups(_processes(), profile, bundle, seen_groups):
            raise RuntimeError("Owned test gateway did not exit; preserving profile for diagnosis")
        _remove_profile(profile)


def main():
    if sys.platform != "darwin":
        raise SystemExit("This smoke runs only on macOS")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path, help="Extracted Nara Agent .app bundle")
    parser.add_argument("--expected-commit", help="Exact 40-character bundled source commit")
    parser.add_argument("--timeout", type=int, default=35)
    args = parser.parse_args()
    if args.expected_commit and not re.fullmatch(r"[0-9a-f]{40}", args.expected_commit):
        parser.error("--expected-commit must be a 40-character lowercase SHA-1")
    if not 5 <= args.timeout <= 120:
        parser.error("--timeout must be between 5 and 120 seconds")
    print(json.dumps(smoke(args.app, args.expected_commit, args.timeout), sort_keys=True))


if __name__ == "__main__":
    main()
