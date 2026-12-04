"""Run one LLM-planned terminal, browser and AppKit mission on owned fixtures."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import threading
import time
from typing import Any

from evals.computer_control_gate.run_gate import HTML, _server
from evals.computer_control_gate.run_model_browser import _cloud_key
from evals.computer_control_gate.run_multisurface import DEFAULT_DRIVER, _appkit_fixture
from evals.computer_use_ax_gate.run_gate import BUTTON, TITLE
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService


MISSION_ID = "owned-model-multisurface-v1"
TASK_ID = "owned-model-multisurface-task"
SESSION_ID = "owned-model-multisurface-agent"
CRITERION = "One model turn produces a terminal hash, one browser POST, and one owned AppKit click"


def _calls(messages: list[Any]) -> list[dict[str, Any]]:
    """Flatten direct calls and the deferred tool_call envelope used by computer_use."""
    calls: list[dict[str, Any]] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        for tool_call in message.get("tool_calls") or []:
            if not isinstance(tool_call, dict):
                continue
            function = tool_call.get("function") or {}
            name = function.get("name")
            try:
                args = json.loads(function.get("arguments") or "{}")
            except (TypeError, ValueError):
                args = {}
            if name == "tool_call":
                calls.extend(item for item in args.get("calls", []) if isinstance(item, dict))
            elif isinstance(name, str):
                calls.append({"name": name, "arguments": args})
    return calls


def _tool_text(messages: list[Any], name: str) -> str:
    return "\n".join(str(item.get("content") or "") for item in messages
                     if isinstance(item, dict) and item.get("role") == "tool"
                     and item.get("tool_name") == name)


def _call_computer(args: dict[str, Any]) -> dict[str, Any]:
    from model_tools import handle_function_call

    raw = handle_function_call("computer_use", args, task_id="preflight", session_id=SESSION_ID)
    result = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(result, dict):
        raise RuntimeError("computer_use preflight returned no object")
    return result


def _owned_window(pid: int) -> tuple[int, int]:
    listing = _call_computer({"action": "list_windows"})
    matches = [item for item in listing.get("windows", [])
               if item.get("pid") == pid and item.get("title") == TITLE]
    if len(matches) != 1:
        raise RuntimeError("owned AppKit window not uniquely visible")
    window_id = matches[0]["window_id"]
    capture = _call_computer({"action": "capture", "mode": "ax", "pid": pid, "window_id": window_id})
    buttons = [item.get("index") for item in capture.get("elements", [])
               if item.get("role") == "AXButton" and item.get("label") == BUTTON]
    if len(buttons) != 1 or type(buttons[0]) is not int:
        raise RuntimeError("owned AppKit button not uniquely visible")
    return window_id, buttons[0]


def _scope_desktop(pid: int, window_id: int, button: int):
    """Limit the live model to observing and clicking the disposable fixture."""
    from tools.computer_use import tool as computer

    original = computer._dispatch

    def scoped(backend, action, args, **kwargs):
        target = getattr(backend, "_last_target", None) or {}
        capture = (action == "capture" and args.get("mode") == "ax"
                   and args.get("pid") == pid and args.get("window_id") == window_id)
        click = (action == "click" and args.get("element") == button
                 and target.get("pid") == pid and target.get("window_id") == window_id)
        if not (capture or click):
            return json.dumps({"ok": False, "error": "outside owned AppKit fixture"})
        result = original(backend, action, args, **kwargs)
        if capture and isinstance(result, dict):
            # macOS AX includes global menu items even for a PID-scoped window.
            # Only fixture elements need to enter this model-facing test result.
            elements = [item for item in result.get("elements", [])
                        if ((item.get("role") == "AXWindow" and item.get("label") == TITLE)
                            or (item.get("role") == "AXButton" and item.get("label") == BUTTON)
                            or item.get("label") in ("PENDING", "CLICKED"))]
            summary = "\n".join(f"#{item['index']} {item['role']} {item.get('label')!r}"
                                for item in elements)
            return {**result, "elements": elements, "total_elements": len(elements),
                    "summary": summary, "filtered_to_owned_fixture": True}
        return result

    computer._dispatch = scoped
    computer.set_approval_callback(lambda command, *_args, **_kwargs:
                                   "once" if command == f"computer_use: click element #{button}" else "deny")
    return computer, original


def _observed(calls: list[dict[str, Any]], messages: list[Any], sha: str,
              submissions: int, clicked: Path, pid: int, window_id: int, button: int) -> dict[str, bool]:
    names = [item.get("name") for item in calls]
    actions = [item.get("arguments") or {} for item in calls if item.get("name") == "computer_use"]
    return {
        "terminal_hash": "terminal" in names and sha in _tool_text(messages, "terminal"),
        "browser_post": ("browser_exec" in names and submissions == 1
                         and "nara-owned-commit:1" in _tool_text(messages, "browser_exec")),
        "desktop_marker": clicked.is_file() and clicked.read_text(encoding="utf-8") == "clicked\n"
            and any(item.get("action") == "click" and item.get("element") == button
                    for item in actions),
        "desktop_capture": any(item.get("action") == "capture" and item.get("pid") == pid
                               and item.get("window_id") == window_id for item in actions),
    }


def run_gate(root: Path, *, driver: Path = DEFAULT_DRIVER, model: str = "glm-5.3-flash:cloud") -> dict[str, Any]:
    from nara_state import SessionDB
    from run_agent import AIAgent
    from tools.browser_session_lifecycle import emergency_cleanup_all_sessions
    from tools.browser_use_cli import stop_harness_daemons
    from tools.computer_use.tool import release_computer_use_session

    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    (profile / "config.yaml").write_text(json.dumps({
        "browser": {"backend": "browser-use", "engine": "auto"},
        "display": {"quiet": True},
    }), encoding="utf-8")
    page = root / "page.html"
    page.write_text(HTML, encoding="utf-8")
    sha = hashlib.sha256(page.read_bytes()).hexdigest()
    state = {"submissions": 0}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    old_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    result: dict[str, Any] = {"schema_version": 1, "status": "blocked",
        "provider": "ollama-cloud", "model_requested": model, "server_model_attested": False,
        "fixture_sha256": sha, "profile_scope": "isolated_local_test"}
    agent = db = computer = original_dispatch = None
    missions = MissionStore.open_default()
    try:
        with _appkit_fixture(root, driver.resolve()) as (pid, clicked, _press):
            window_id, button = _owned_window(pid)
            computer, original_dispatch = _scope_desktop(pid, window_id, button)
            missions.create(Mission(mission_id=MISSION_ID, objective=CRITERION,
                completion_criteria=[CRITERION], session_id=SESSION_ID,
                runtime_version="model-multisurface-gate-v1"),
                actor_id="fixture", idempotency_key="model-multi:create")
            missions.transition(MISSION_ID, "planned", idempotency_key="model-multi:planned")
            missions.transition(MISSION_ID, "running", idempotency_key="model-multi:running")
            missions.request_task(MISSION_ID, "model-multi:task", {"title": CRITERION})
            missions.link_task(MISSION_ID, "model-multi:task", TASK_ID, "running")
            db = SessionDB(db_path=profile / "state.db")
            agent = AIAgent(provider="ollama-cloud", base_url="https://ollama.com/v1",
                api_key=_cloud_key(), model=model, session_db=db, session_id=SESSION_ID,
                quiet_mode=True, platform="cli", enabled_toolsets=["terminal", "browser", "computer_use"],
                max_iterations=12, run_budget_seconds=180, max_tokens=700,
                skip_context_files=True, skip_memory=True, skip_background_review=True,
                save_trajectories=False, cwd=str(root))
            prompt = (f"Execute uma tarefa de teste em três superfícies, nesta ordem. "
                f"1) Use terminal para calcular SHA-256 do arquivo absoluto {page}. "
                f"2) Use browser_exec para abrir {url}, clicar uma única vez no botão #commit "
                "e ler o resultado. Não use terminal nem HTTP direto para esta etapa. "
                f"3) Use computer_use com capture mode=ax, pid={pid}, window_id={window_id} "
                f"para observar a janela própria {TITLE!r}; clique uma única vez no botão "
                f"{BUTTON!r} pelo índice observado. Não clique em outras janelas nem repita "
                "ações com efeito incerto. Reporte os três resultados.")
            started = time.monotonic()
            answer = agent.run_conversation(prompt, task_id=TASK_ID)
            messages = answer.get("messages", [])
            calls = _calls(messages)
            effects = _observed(calls, messages, sha, state["submissions"],
                                clicked, pid, window_id, button)
            result.update(completed=answer.get("completed") is True,
                tool_calls=[item.get("name") for item in calls], effects=effects,
                independent_submissions=state["submissions"],
                wall_seconds=round(time.monotonic() - started, 2),
                api_calls=agent.session_api_calls,
                final_response=str(answer.get("final_response") or "")[:800])
            receipts = ReceiptStore(missions)
            mission = missions.get(MISSION_ID)
            for receipt_id, payload in mission.receipts.items():
                if payload.get("tool") == "computer_use" and payload.get("effect_status") == "unknown":
                    if effects["desktop_marker"]:
                        receipts.settle(MISSION_ID, receipt_id, EffectStatus.CONFIRMED,
                            observed_result={"owned_marker": "clicked"},
                            verification_method="independent AppKit marker",
                            verification_status=VerificationStatus.PASS,
                            idempotency_key=f"model-multi:marker:{receipt_id}")
            mission = missions.get(MISSION_ID)
            result["receipt_tools"] = sorted(payload.get("tool") for payload in mission.receipts.values())
            result["receipt_statuses"] = sorted(payload.get("effect_status") for payload in mission.receipts.values())
            result["status"] = "passed" if (
                result["completed"] and all(effects.values())
                and {"terminal", "browser_exec", "computer_use"}.issubset(result["receipt_tools"])
                and all(status == "confirmed" for status in result["receipt_statuses"])
            ) else "failed"
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, TimeoutError) as exc:
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["independent_submissions"] = state["submissions"]
        if computer is not None:
            computer._dispatch = original_dispatch
            computer.set_approval_callback(None)
        if agent is not None:
            agent.close()
        if db is not None:
            db.close()
        release_computer_use_session(SESSION_ID)
        stop_harness_daemons()
        emergency_cleanup_all_sessions()
        server.shutdown()
        server.server_close()
        if old_home is None:
            os.environ.pop("NARA_HOME", None)
        else:
            os.environ["NARA_HOME"] = old_home
        result_path = root / "result.json"
        observed_path = root / "observed.json"
        observed_path.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                            sort_keys=True) + "\n", encoding="utf-8")
        if missions.get(MISSION_ID) is not None:
            artifact = ArtifactStore(missions, root / "artifacts").put_file(
                MISSION_ID, observed_path, producer_id="independent-verifier",
                media_type="application/json")
            VerificationService(missions, ArtifactStore(missions, root / "artifacts")).record(Verification(
                verification_id="model-multi:verify", mission_id=MISSION_ID,
                criterion=CRITERION, verifier_id="independent-verifier", executor_id=SESSION_ID,
                status=VerificationStatus.PASS if result["status"] == "passed" else VerificationStatus.FAIL,
                evidence_artifact_ids=[artifact.artifact_id],
                method="terminal output, loopback POST counter, independent AppKit marker and receipt statuses",
                explanation="all observed effects passed" if result["status"] == "passed"
                            else result.get("error", "one or more independent effects absent")))
            if result["status"] == "passed":
                missions.transition(MISSION_ID, "verifying", idempotency_key="model-multi:verifying")
                mission = missions.transition(MISSION_ID, "completed", idempotency_key="model-multi:completed")
            else:
                status = "needs_input" if state["submissions"] or (root / "clicked").exists() else "failed"
                mission = missions.transition(MISSION_ID, status,
                    reason=result.get("error", "independent gate did not pass"),
                    idempotency_key="model-multi:blocked")
            result["mission_status"] = mission.status.value
            result["artifact_id"] = artifact.artifact_id
            result["event_count"] = len(missions.events(MISSION_ID))
        result_path.write_text(json.dumps(result, ensure_ascii=False, indent=2,
                                          sort_keys=True) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--driver", type=Path, default=DEFAULT_DRIVER)
    parser.add_argument("--model", default="glm-5.3-flash:cloud")
    args = parser.parse_args()
    result = run_gate(args.root, driver=args.driver, model=args.model)
    print(json.dumps({key: result.get(key) for key in (
        "status", "mission_status", "tool_calls", "effects", "receipt_tools",
        "receipt_statuses", "independent_submissions", "error")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
