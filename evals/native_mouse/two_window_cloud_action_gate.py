"""Cloud-model selection and native actions across two disposable owned windows."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import sys

from evals.native_mouse.llm_gate import run_bounded_worker
from evals.native_mouse.semantic_window_cloud_v6 import _cloud_key
from evals.native_mouse.two_window_gate import model_prompt, parse_plan, run_gate


MODEL = "glm-5.3-flash:cloud"
SESSION = "nara-owned-two-window-cloud-actions-v1"
DEADLINE_SECONDS = 90


def model_plan(root: Path, observation: dict) -> dict:
    from nara_state import SessionDB
    from run_agent import AIAgent

    db = SessionDB(db_path=Path(os.environ["NARA_HOME"]) / "state.db")
    agent = None
    try:
        agent = AIAgent(
            provider="ollama-cloud", base_url="https://ollama.com/v1", api_key=_cloud_key(),
            model=MODEL, session_db=db, session_id=SESSION, quiet_mode=True,
            platform="cli", enabled_toolsets=["native_fixture_plan_no_tools"],
            max_iterations=1, run_budget_seconds=DEADLINE_SECONDS, max_tokens=400,
            skip_context_files=True, skip_memory=True, skip_background_review=True,
            save_trajectories=False, cwd=str(root),
        )
        result = agent.run_conversation(model_prompt(observation))
        answer = str(result.get("final_response") or "")
        (root / "model-response.txt").write_text(answer, encoding="utf-8")
        if not result.get("completed") or agent.session_api_calls != 1:
            raise ValueError("cloud planner did not complete exactly one inference")
        plan = parse_plan(answer)
        return {**plan, "receipt": {
            "source": "nara_AIAgent", "provider": agent.provider,
            "model_requested": MODEL, "model_recorded": agent.model,
            "server_model_attested": False, "session_id": SESSION,
            "completed": True, "api_calls": agent.session_api_calls,
            "cost_status": agent.session_cost_status,
            "response_sha256": hashlib.sha256(answer.encode()).hexdigest(),
        }}
    finally:
        if agent is not None:
            agent.close()
        db.close()


def planner_for(root: Path):
    def plan(observation: dict) -> dict:
        (root / "owned-observation.json").write_text(
            json.dumps(observation, sort_keys=True) + "\n", encoding="utf-8")
        (root / "model-invocation.json").write_text(json.dumps({
            "provider": "ollama-cloud", "model_requested": MODEL,
            "server_model_attested": False, "deadline_seconds": DEADLINE_SECONDS,
            "prompt_version": SESSION,
        }, sort_keys=True) + "\n", encoding="utf-8")
        run_bounded_worker(
            [sys.executable, "-m", "evals.native_mouse.two_window_cloud_action_gate",
             "--root", str(root), "--worker"],
            timeout_seconds=DEADLINE_SECONDS, env=os.environ.copy())
        return json.loads((root / "model-worker-plan.json").read_text(encoding="utf-8"))
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    if args.worker:
        observation = json.loads((root / "owned-observation.json").read_text(encoding="utf-8"))
        proposal = model_plan(root, observation)
        (root / "model-worker-plan.json").write_text(
            json.dumps(proposal, sort_keys=True) + "\n", encoding="utf-8")
        return 0
    outcome = run_gate(root, planner_for(root))
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
