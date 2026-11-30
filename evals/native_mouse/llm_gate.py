"""Ask Nara's local reasoning model to plan actions on one owned native fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener

from evals.native_mouse.run_gate import EXPECTED, TITLE, run_gate


MODEL_SESSION = "nara-owned-native-mouse-model-v1"
PLANNER_DEADLINE_SECONDS = 90


def local_model(endpoint: str, name: str) -> tuple[str, str]:
    parsed = urlsplit(endpoint)
    if (parsed.scheme != "http" or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
            or parsed.username or parsed.password or parsed.path not in {"", "/"}
            or parsed.query or parsed.fragment):
        raise ValueError("model endpoint must be local HTTP without credentials")
    endpoint = endpoint.rstrip("/")
    opener = build_opener(ProxyHandler({}))
    with opener.open(endpoint + "/api/tags", timeout=10) as response:
        rows = json.load(response).get("models", [])
    match = [row for row in rows if row.get("name") == name and isinstance(row.get("digest"), str)]
    if len(match) != 1:
        raise ValueError("exact Ollama model is unavailable")
    return endpoint, match[0]["digest"]


def model_prompt(capture: dict) -> str:
    """Show the model only the owned window's AX geometry, never other apps."""
    elements = [{key: row.get(key) for key in ("index", "role", "label", "bounds")}
                for row in capture.get("elements", [])
                if (row.get("role"), row.get("label")) in {
                    ("AXWindow", TITLE), ("AXTextField", "fixture-input"), ("AXButton", "Record")}]
    return ("You control a disposable Nara-owned AppKit window called " + TITLE + ". "
            "Return ONLY JSON: {\"actions\":[{\"action\":\"click\",\"coordinate\":[x,y]},"
            "{\"action\":\"type\",\"text\":\"" + EXPECTED + "\"},"
            "{\"action\":\"click\",\"element\":button_index}]}. "
            "Choose the first click inside the text field in window-local screenshot pixels. "
            "Compute it from the AX text field and AX window bounds and screenshot width/height; "
            "then choose the Record button index. No other app or action is allowed. "
            "This is the entire observation:\n" + json.dumps({
                "width": capture.get("width"), "height": capture.get("height"),
                "elements": elements}, ensure_ascii=False, sort_keys=True))


def parse_plan(answer: str) -> dict:
    raw = str(answer or "").strip()
    if raw.startswith("```"):
        lines = raw.splitlines()
        if lines[-1].strip() == "```":
            raw = "\n".join(lines[1:-1])
    value = json.loads(raw)
    if not isinstance(value, dict) or set(value) != {"actions"}:
        raise ValueError("model plan must contain only actions")
    return value


def plan_with_agent(root: Path, capture: dict, endpoint: str, model: str, digest: str) -> dict:
    from nara_state import SessionDB
    from run_agent import AIAgent

    home = Path(os.environ["NARA_HOME"])
    db = SessionDB(db_path=home / "state.db")
    agent = None
    try:
        agent = AIAgent(provider="custom", base_url=endpoint + "/v1", api_key="ollama",
                        model=model, session_db=db, session_id=MODEL_SESSION, quiet_mode=True,
                        platform="cli", enabled_toolsets=["native_fixture_plan_no_tools"],
                        max_iterations=1, run_budget_seconds=120, max_tokens=600,
                        skip_memory=True, skip_background_review=True,
                        cwd=str(Path(__file__).resolve().parents[2]))
        result = agent.run_conversation(model_prompt(capture))
        answer = str(result.get("final_response") or "")
        (root / "model-response.txt").write_text(answer, encoding="utf-8")
        parsed = parse_plan(answer)
        return {"actions": parsed["actions"], "receipt": {
            "source": "nara_AIAgent", "model": model, "model_digest": digest,
            "session_id": MODEL_SESSION, "completed": bool(result.get("completed")),
            "response_sha256": hashlib.sha256(answer.encode()).hexdigest()}}
    finally:
        if agent is not None:
            agent.close()
        db.close()


def run_bounded_worker(command: list[str], *, timeout_seconds: float,
                       env: dict[str, str]) -> None:
    """Kill only the owned worker process group when a model call exceeds the gate deadline."""
    worker = subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              start_new_session=True)
    try:
        _, stderr = worker.communicate(timeout=timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        try:
            os.killpg(worker.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            worker.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(worker.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            worker.communicate(timeout=5)
        raise TimeoutError(f"local model planner exceeded {timeout_seconds:g}s hard deadline") from exc
    if worker.returncode != 0:
        raise RuntimeError(f"local model planner exited {worker.returncode}: "
                           f"{stderr.decode(errors='replace')[-1200:]}")


def planner_for(root: Path, endpoint: str, model: str, digest: str,
                *, timeout_seconds: float = PLANNER_DEADLINE_SECONDS):
    def plan(capture: dict) -> dict:
        observation = root / "owned-capture.json"
        output = root / "model-worker-plan.json"
        observation.write_text(json.dumps(capture, ensure_ascii=False, sort_keys=True) + "\n",
                               encoding="utf-8")
        (root / "model-invocation.json").write_text(json.dumps({
            "model": model, "model_digest": digest, "planner_deadline_seconds": timeout_seconds,
            "prompt_version": MODEL_SESSION}, sort_keys=True, indent=2) + "\n", encoding="utf-8")
        command = [sys.executable, "-m", "evals.native_mouse.llm_gate", "--root", str(root),
                   "--model", model, "--endpoint", endpoint, "--worker", "--digest", digest]
        run_bounded_worker(command, timeout_seconds=timeout_seconds, env=os.environ.copy())
        return json.loads(output.read_text(encoding="utf-8"))
    return plan


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", required=True, type=Path)
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--endpoint", default="http://127.0.0.1:11434")
    parser.add_argument("--worker", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--digest", help=argparse.SUPPRESS)
    args = parser.parse_args()
    root = args.root.resolve()
    endpoint, digest = local_model(args.endpoint, args.model)
    if args.worker:
        if digest != args.digest:
            raise ValueError("owned local model digest changed before planning")
        capture = json.loads((root / "owned-capture.json").read_text(encoding="utf-8"))
        proposal = plan_with_agent(root, capture, endpoint, args.model, digest)
        (root / "model-worker-plan.json").write_text(json.dumps(proposal, ensure_ascii=False,
                                                                 sort_keys=True) + "\n", encoding="utf-8")
        return 0
    outcome = run_gate(root, planner=planner_for(root, endpoint, args.model, digest))
    print(json.dumps(outcome, ensure_ascii=False, sort_keys=True))
    return 0 if outcome["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
