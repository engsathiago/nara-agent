"""Exercise one Mission Store through real CLI and authenticated dashboard HTTP."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = Path(__file__).resolve().parents[2]


def _env(profile: Path) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items()
           if key in {"PATH", "HOME", "LANG", "TZ", "PYTHONPATH", "SYSTEMROOT", "WINDIR"}}
    env["NARA_HOME"] = str(profile)
    env["PYTHONPATH"] = os.pathsep.join(filter(None, [str(REPO), env.get("PYTHONPATH")]))
    return env


def _cli(env: dict[str, str], *args: str) -> dict:
    completed = subprocess.run(
        [sys.executable, "-m", "nara_cli.main", "mission", *args],
        cwd=REPO, env=env, capture_output=True, text=True, timeout=60, check=False,
    )
    if completed.returncode:
        raise RuntimeError(f"mission CLI exited {completed.returncode}: {completed.stderr[-350:]}")
    payload = json.loads(completed.stdout)
    if not isinstance(payload, dict):
        raise ValueError("mission CLI did not return an object")
    return payload


def _port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _get(port: int, path: str, token: str | None) -> tuple[int, dict | None]:
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, None


@contextmanager
def _dashboard(root: Path, env: dict[str, str], label: str):
    port = _port()
    token_file = root / f"{label}.token"
    stderr_file = root / f"{label}.stderr"
    with stderr_file.open("w", encoding="utf-8") as stderr:
        child = subprocess.Popen(  # health: allow HX006 -- owned process group is reaped on every path
            [sys.executable, "-m", "evals.mission_surface_gate.server",
             "--port", str(port), "--token-file", str(token_file)],
            cwd=REPO, env=env, stdout=subprocess.DEVNULL, stderr=stderr,
            start_new_session=True,
        )
        try:
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                if child.poll() is not None:
                    raise RuntimeError(f"dashboard host exited {child.returncode}: "
                                       f"{stderr_file.read_text(encoding='utf-8')[-350:]}")
                if token_file.is_file():
                    token = token_file.read_text(encoding="utf-8")
                    try:
                        status, _ = _get(port, "/api/plugins/mission-control/state", token)
                    except (OSError, json.JSONDecodeError):
                        pass
                    else:
                        if status == 200:
                            yield port, token
                            return
                        raise RuntimeError(f"dashboard API returned {status}")
                time.sleep(0.1)
            raise TimeoutError("dashboard API did not start within 45 seconds")
        finally:
            if child.poll() is None:
                os.killpg(child.pid, signal.SIGTERM)
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    os.killpg(child.pid, signal.SIGKILL)
                    child.wait(timeout=5)
            token_file.unlink(missing_ok=True)


def _event_hash(events: list[dict]) -> str:
    return hashlib.sha256(json.dumps(events, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def run(output: Path) -> dict:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    profile = output / "profile"
    profile.mkdir()
    env = _env(profile)
    mission_id = "surface-gate-mission"
    report = {
        "schema_version": 1, "gate": "cli-to-dashboard-mission-projection",
        "status": "blocked", "profile_scope": "isolated",
        "desktop_client_exercised": False, "gateway_mission_resume_exercised": False,
    }
    try:
        created = _cli(env, "create", "Observe one durable mission",
                       "--criterion", "Mission event log remains consistent",
                       "--mission-id", mission_id, "--idempotency-key", "surface-gate-create")
        if created.get("mission_id") != mission_id or created.get("status") != "draft":
            raise ValueError("CLI did not create the expected draft mission")
        with _dashboard(output, env, "before") as (port, token):
            unauthorized, _ = _get(port, f"/api/plugins/mission-control/missions/{mission_id}", None)
            status, before = _get(port, f"/api/plugins/mission-control/missions/{mission_id}", token)
            state_status, state_before = _get(port, "/api/plugins/mission-control/state", token)
        if unauthorized != 401 or status != 200 or state_status != 200:
            raise ValueError("authenticated dashboard request or unauthenticated denial failed")
        if (before["mission"] != created or len(before["events"]) != 1
                or state_before["authority"] != "mission_control"
                or len(state_before["missions"]) != 1
                or state_before["missions"][0]["mission_id"] != mission_id):
            raise ValueError("CLI creation and dashboard projection differ")

        _cli(env, "transition", mission_id, "planned",
             "--idempotency-key", "surface-gate-planned")
        cli_after = _cli(env, "show", mission_id, "--events")
        with _dashboard(output, env, "after") as (port, token):
            status, after = _get(port, f"/api/plugins/mission-control/missions/{mission_id}", token)
            state_status, state_after = _get(port, "/api/plugins/mission-control/state", token)
        expected = {key: value for key, value in cli_after.items() if key != "events"}
        if (status != 200 or state_status != 200 or after["mission"] != expected
                or after["events"] != cli_after["events"] or len(after["events"]) != 2
                or state_after["missions"][0]["status"] != "planned"
                or state_after["summary"]["missions"] != 1):
            raise ValueError("fresh dashboard process did not reconstruct CLI mission events")
        report.update(status="passed", mission_id=mission_id,
                      unauthenticated_status=unauthorized, dashboard_processes=2,
                      event_count_before=len(before["events"]),
                      event_count_after=len(after["events"]),
                      event_log_sha256=_event_hash(after["events"]),
                      cli_dashboard_event_log_equal=True,
                      duplicate_missions=state_after["summary"]["missions"] - 1)
    except (OSError, RuntimeError, TimeoutError, ValueError, KeyError, TypeError,
            json.JSONDecodeError, subprocess.TimeoutExpired) as exc:
        report["reason"] = str(exc)
    (output / "result.json").write_text(
        json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = run(args.output)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
