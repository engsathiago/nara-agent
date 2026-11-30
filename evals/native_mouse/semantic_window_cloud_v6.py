"""Single cloud-model selection gate on two owned macOS fixture windows.

The credential stays in the worker process and never enters the fixture
observation, command line, result, or repository. This eval harness accepts
an operator-provided local credential file path.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys
import time

from dotenv import dotenv_values

from evals.native_mouse.llm_gate import run_bounded_worker
from evals.native_mouse.semantic_window_gate import model_prompt, parse_selection, run_gate
from evals.native_mouse import two_window_gate as owned
from evals.native_mouse.run_gate import _element


MODEL = "glm-5.3-flash:cloud"
PROVIDER = "ollama-cloud"
ENDPOINT = "https://ollama.com/v1"
MODEL_SESSION = "nara-owned-semantic-window-cloud-v6"
DEADLINE_SECONDS = 90
SOURCE = "nara_AIAgent_ollama_cloud"
AX_ATTEMPTS = 3
AX_RETRY_SECONDS = 0.4


def _cloud_key() -> str:
    file_path = os.environ.get("NARA_CLOUD_PROBE_ENV_FILE", "")
    if not file_path or not Path(file_path).is_file():
        raise RuntimeError("cloud probe credential file unavailable")
    value = dotenv_values(file_path).get("OLLAMA_API_KEY")
    if not isinstance(value, str) or not value:
        raise RuntimeError("cloud probe credential unavailable")
    return value


def _model_select(root: Path, observation: dict) -> dict:
    from nara_state import SessionDB
    from run_agent import AIAgent

    db = SessionDB(db_path=Path(os.environ["NARA_HOME"]) / "state.db")
    agent = None
    try:
        agent = AIAgent(
            provider=PROVIDER, base_url=ENDPOINT, api_key=_cloud_key(), model=MODEL,
            session_db=db, session_id=MODEL_SESSION, quiet_mode=True,
            platform="cli", enabled_toolsets=["native_fixture_plan_no_tools"],
            max_iterations=1, run_budget_seconds=DEADLINE_SECONDS,
            max_tokens=200, skip_context_files=True, skip_memory=True,
            skip_background_review=True, save_trajectories=False, cwd=str(root),
        )
        result = agent.run_conversation(model_prompt(observation))
        answer = str(result.get("final_response") or "")
        (root / "model-response.txt").write_text(answer, encoding="utf-8")
        if not result.get("completed") or agent.session_api_calls != 1:
            raise ValueError("cloud model did not complete exactly one inference")
        return {"window_id": parse_selection(answer), "receipt": {
            "source": SOURCE, "provider": agent.provider, "model_requested": MODEL,
            "model_recorded": agent.model, "server_model_attested": False,
            "session_id": MODEL_SESSION, "completed": True, "api_calls": agent.session_api_calls,
            "cost_status": agent.session_cost_status,
            "response_sha256": hashlib.sha256(answer.encode()).hexdigest(),
        }}
    finally:
        if agent is not None:
            agent.close()
        db.close()


def _selector(root: Path):
    def select(observation: dict) -> dict:
        (root / "owned-observation.json").write_text(
            json.dumps(observation, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        (root / "model-invocation.json").write_text(json.dumps({
            "provider": PROVIDER, "model_requested": MODEL,
            "server_model_attested": False, "deadline_seconds": DEADLINE_SECONDS,
            "prompt_version": MODEL_SESSION,
        }, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        command = [sys.executable, "-m", "evals.native_mouse.semantic_window_cloud_v6",
                   "--worker", "--root", str(root)]
        run_bounded_worker(command, timeout_seconds=DEADLINE_SECONDS, env=os.environ.copy())
        return json.loads((root / "model-worker-selection.json").read_text(encoding="utf-8"))
    return select


def stable_owned_capture(target: dict) -> dict:
    """Rebind by exact owned PID/title; retry read-only AX before any input."""
    last_reason = "owned Report window unavailable"
    for attempt in range(AX_ATTEMPTS):
        try:
            windows = owned._call({"action": "list_windows"}).get("windows", [])
            matches = [w for w in windows if w.get("pid") == target["child"].pid
                       and w.get("title") == target["title"]]
            if len(matches) > 1:
                raise ValueError("ambiguous owned Report windows")
            if len(matches) == 1 and not matches[0].get("off_screen"):
                window_id = matches[0]["window_id"]
                capture = owned._call({"action": "capture", "mode": "ax",
                                       "pid": target["child"].pid, "window_id": window_id})
                owned._point(capture, target["title"])
                _element(capture, "AXButton", target["button"])
                target["window_id"] = window_id
                return capture
            last_reason = "exact owned Report window not visible"
        except (OSError, RuntimeError, KeyError, TypeError) as exc:
            last_reason = str(exc)
        except ValueError as exc:
            if str(exc) == "ambiguous owned Report windows":
                raise
            last_reason = str(exc)
        if attempt + 1 < AX_ATTEMPTS:
            time.sleep(AX_RETRY_SECONDS)
    raise ValueError(f"fresh owned AX unavailable after {AX_ATTEMPTS} read-only attempts: {last_reason}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.worker:
        observation = json.loads((root / "owned-observation.json").read_text(encoding="utf-8"))
        proposal = _model_select(root, observation)
        (root / "model-worker-selection.json").write_text(
            json.dumps(proposal, sort_keys=True) + "\n", encoding="utf-8")
        return 0
    outcome = run_gate(root, _selector(root), expected_source=SOURCE,
                       fresh_capture=stable_owned_capture)
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
