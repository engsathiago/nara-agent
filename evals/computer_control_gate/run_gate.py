"""Exercise Nara terminal and browser tools against one owned loopback page."""

from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import threading
import urllib.request
from typing import Any, Callable

from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService


HTML = ("<html><head><title>Nara owned control gate</title></head>"
        "<body><form method='POST' action='/record'>"
        "<button id='commit' type='submit'>Confirmar</button></form></body></html>")
MISSION_ID = "owned-computer-control-v1"
CRITERION = "One browser form submission is observed independently and survives browser restart"
ToolCall = Callable[[str, dict[str, Any], str], dict[str, Any]]


def _tool_call(name: str, args: dict[str, Any], task_id: str) -> dict[str, Any]:
    from model_tools import handle_function_call
    value = json.loads(handle_function_call(name, args, task_id=task_id))
    if not isinstance(value, dict):
        raise ValueError(f"{name} did not return a JSON object")
    return value


def _restart_browser() -> None:
    from tools.browser_use_cli import stop_harness_daemons
    from tools.browser_session_lifecycle import emergency_cleanup_all_sessions
    stop_harness_daemons()
    emergency_cleanup_all_sessions()


def _server(state: dict[str, int]) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path == "/state":
                body = json.dumps({"submissions": state["submissions"]}).encode()
                mime = "application/json"
            elif self.path == "/":
                body = HTML.encode()
                mime = "text/html; charset=utf-8"
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self) -> None:
            if self.path != "/record":
                self.send_error(404)
                return
            state["submissions"] += 1
            body = ("<html><head><title>Nara committed</title></head>"
                    f"<body>nara-owned-commit:{state['submissions']}</body></html>").encode()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args: Any) -> None:
            return

    return ThreadingHTTPServer(("127.0.0.1", 0), Handler)


def _state(url: str) -> int:
    with urllib.request.urlopen(url + "state", timeout=5) as response:
        return int(json.load(response)["submissions"])


def run_gate(root: Path, *, tool_call: ToolCall = _tool_call,
             restart_browser: Callable[[], None] = _restart_browser) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    (profile / "config.yaml").write_text(json.dumps({
        "browser": {"backend": "browser-use", "engine": "auto"},
        "display": {"quiet": True},
    }), encoding="utf-8")
    html_path = root / "page.html"
    html_path.write_text(HTML, encoding="utf-8")
    html_sha = hashlib.sha256(html_path.read_bytes()).hexdigest()
    state = {"submissions": 0}
    server = _server(state)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    previous_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    result: dict[str, Any] = {"schema_version": 1, "gate": "owned Nara terminal/browser control",
                              "status": "blocked", "fixture_sha256": html_sha,
                              "profile_scope": "isolated_local_test"}
    try:
        missions = MissionStore(root / "missions.db")
        missions.create(Mission(mission_id=MISSION_ID,
            objective="Inspect an owned page and submit one form through Nara tools",
            completion_criteria=[CRITERION], runtime_version="computer-control-gate-v1"),
            actor_id="fixture", idempotency_key="computer:create")
        missions.transition(MISSION_ID, "planned", idempotency_key="computer:planned")
        missions.transition(MISSION_ID, "running", idempotency_key="computer:running")
        receipts = ReceiptStore(missions)
        for receipt_id, name, target in (
            ("terminal-fixture", "terminal", str(html_path)),
            ("browser-submit", "browser_exec", url),
        ):
            receipts.prepare(Receipt(receipt_id=receipt_id, mission_id=MISSION_ID,
                task_id=receipt_id, intention=f"verify {name} on owned fixture",
                agent_id="nara-owned-control", tool=name, target=target,
                idempotency_key=f"computer:{receipt_id}:v1"))
        terminal_args = {"command": "python -c \"import hashlib; print(hashlib.sha256(open('page.html','rb').read()).hexdigest())\"",
                         "workdir": str(root), "timeout": 20}
        terminal = tool_call("terminal", terminal_args, "computer-terminal")
        if terminal.get("exit_code") != 0 or terminal.get("output", "").strip() != html_sha:
            raise ValueError("Nara terminal did not hash the exact owned fixture")
        receipts.settle(MISSION_ID, "terminal-fixture", EffectStatus.CONFIRMED,
                        observed_result={"fixture_sha256": html_sha},
                        verification_method="independent Python SHA-256 comparison",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="computer:terminal-confirmed")

        browser_code = (f"# Submitting the owned form\nnew_tab({url!r})\nwait_for_load()\n"
                        "js(\"document.querySelector('#commit').click()\")\n"
                        "wait_for_load()\nprint(js(\"document.body.innerText\"))")
        browser_args = {"code": browser_code, "session": "nara-owned-control", "timeout_s": 90}
        browser = tool_call("browser_exec", browser_args, "computer-browser")
        if browser.get("success") is not True or "nara-owned-commit:1" not in browser.get("output", ""):
            raise ValueError("Nara browser did not report the owned form submission")
        if _state(url) != 1:
            raise ValueError("browser claimed success without an independently observed POST")
        receipts.settle(MISSION_ID, "browser-submit", EffectStatus.CONFIRMED,
                        observed_result={"submissions": 1},
                        verification_method="independent loopback server state",
                        verification_status=VerificationStatus.PASS,
                        idempotency_key="computer:browser-confirmed")

        restart_browser()
        resumed_code = (f"# Checking the owned page after restart\nnew_tab({(url + 'state')!r})\n"
                        "wait_for_load()\nprint(js(\"document.body.innerText\"))")
        resumed_args = {"code": resumed_code, "session": "nara-owned-control", "timeout_s": 90}
        resumed = tool_call("browser_exec", resumed_args, "computer-browser-resume")
        if resumed.get("success") is not True or '"submissions": 1' not in resumed.get("output", ""):
            raise ValueError("Nara browser did not recover the server state after restart")
        if _state(url) != 1:
            raise ValueError("browser restart duplicated the form submission")
        evidence = root / "observed.json"
        evidence.write_text(json.dumps({"fixture_sha256": html_sha,
            "tool_calls": [
                {"name": "terminal", "args": terminal_args, "result": terminal},
                {"name": "browser_exec", "args": browser_args, "result": browser},
                {"name": "browser_exec", "args": resumed_args, "result": resumed},
            ],
            "independent_submissions": _state(url)}, indent=2), encoding="utf-8")
        artifacts = ArtifactStore(missions, root / "artifacts")
        artifact = artifacts.put_file(MISSION_ID, evidence, producer_id="independent-verifier",
                                      media_type="application/json")
        VerificationService(missions, artifacts).record(Verification(
            verification_id="verify-owned-control", mission_id=MISSION_ID,
            criterion=CRITERION, verifier_id="independent-verifier",
            executor_id="nara-owned-control", status=VerificationStatus.PASS,
            evidence_artifact_ids=[artifact.artifact_id],
            method="server counter read outside browser after browser restart",
            explanation="exactly one POST observed before and after browser restart"))
        missions.transition(MISSION_ID, "verifying", idempotency_key="computer:verifying")
        mission = missions.transition(MISSION_ID, "completed", idempotency_key="computer:completed")
        result.update(status="passed", mission_status=mission.status.value,
                      terminal_tool="terminal", browser_tool="browser_exec",
                      independent_submissions=1, browser_restart_verified=True,
                      artifact_id=artifact.artifact_id, event_count=len(missions.events(MISSION_ID)))
    except (OSError, RuntimeError, ValueError, TimeoutError) as exc:
        result["reason"] = str(exc)
        result["independent_submissions"] = state["submissions"]
        if "receipts" in locals():
            browser_receipt = receipts.get(MISSION_ID, "browser-submit")
            if browser_receipt is not None and browser_receipt.effect_status is EffectStatus.PENDING:
                disposition = EffectStatus.FAILED if state["submissions"] == 0 else EffectStatus.UNKNOWN
                receipts.settle(MISSION_ID, "browser-submit", disposition,
                                error=str(exc), verification_method="independent loopback server state",
                                idempotency_key="computer:browser-unverified")
            current = missions.get(MISSION_ID)
            if current is not None and current.status.value == "running":
                target_status = "failed" if state["submissions"] == 0 else "needs_input"
                current = missions.transition(MISSION_ID, target_status,
                    reason=str(exc), idempotency_key="computer:verification-blocked")
            if current is not None:
                result["mission_status"] = current.status.value
    finally:
        if tool_call is _tool_call:
            from tools.browser_use_cli import stop_harness_daemons
            from tools.browser_session_lifecycle import emergency_cleanup_all_sessions
            stop_harness_daemons()
            emergency_cleanup_all_sessions()
        server.shutdown()
        server.server_close()
        if previous_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = previous_home
        (root / "result.json").write_text(json.dumps(result, indent=2,
                                      ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.root)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.root.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
