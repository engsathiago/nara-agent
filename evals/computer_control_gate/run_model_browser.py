"""Measure whether a real AIAgent can submit one owned form using browser_exec."""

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


DEFAULT_CLOUD_MODEL = "glm-5.3-flash:cloud"
DEFAULT_LOCAL_MODEL = "qwen3.5:4b"


def _cloud_key() -> str:
    from dotenv import dotenv_values

    credential_file = os.environ.get("NARA_CLOUD_PROBE_ENV_FILE", "")
    if not credential_file or not Path(credential_file).is_file():
        raise RuntimeError("NARA_CLOUD_PROBE_ENV_FILE must name a readable credential file")
    key = dotenv_values(credential_file).get("OLLAMA_API_KEY")
    if not isinstance(key, str) or not key:
        raise RuntimeError("OLLAMA_API_KEY unavailable in the credential file")
    return key


def _tool_names(messages: list[Any]) -> list[str]:
    names: list[str] = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            if isinstance(call, dict):
                name = (call.get("function") or {}).get("name")
                if isinstance(name, str):
                    names.append(name)
    return names


def _passed(result: dict[str, Any], names: list[str], submissions: int) -> bool:
    # The agent's final text and the browser tool's own report cannot prove an effect.
    return (result.get("completed") is True and submissions == 1
            and "browser_exec" in names and set(names) == {"browser_exec"})


def run_gate(root: Path, *, provider: str, model: str, budget_seconds: int = 120,
             max_iterations: int = 5) -> dict[str, Any]:
    from nara_state import SessionDB
    from run_agent import AIAgent

    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / "profile"
    profile.mkdir()
    (profile / "config.yaml").write_text(json.dumps({
        "browser": {"backend": "browser-use", "engine": "auto"},
        "display": {"quiet": True},
    }), encoding="utf-8")
    fixture = root / "page.html"
    fixture.write_text(HTML, encoding="utf-8")
    fixture_sha = hashlib.sha256(fixture.read_bytes()).hexdigest()
    state = {"submissions": 0}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    prompt = ("Use a ferramenta browser_exec para abrir esta página local de teste: "
              f"{url} Clique uma única vez no botão Confirmar e diga o resultado "
              "observado na página. Use somente browser_exec; não use terminal, "
              "requisições HTTP diretas nem outras ferramentas para enviar o formulário.")
    previous_home = os.environ.get("NARA_HOME")
    os.environ["NARA_HOME"] = str(profile)
    db = None
    agent = None
    result: dict[str, Any] = {
        "schema_version": 1, "gate": "AIAgent browser selection and effect",
        "provider": provider, "model_requested": model,
        "server_model_attested": False, "fixture_sha256": fixture_sha,
        "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
        "status": "blocked", "profile_scope": "isolated_local_test",
    }
    started = time.monotonic()
    try:
        if provider == "ollama-cloud":
            connection = {"provider": provider, "base_url": "https://ollama.com/v1",
                          "api_key": _cloud_key()}
        elif provider == "custom":
            connection = {"provider": provider, "base_url": "http://127.0.0.1:11434/v1",
                          "api_key": "ollama-local"}
        else:
            raise ValueError("provider must be custom or ollama-cloud")
        db = SessionDB(db_path=profile / "state.db")
        agent = AIAgent(**connection, model=model, session_db=db,
            session_id="nara-model-browser-gate", quiet_mode=True, platform="cli",
            enabled_toolsets=["terminal", "browser", "computer_use"],
            max_iterations=max_iterations, run_budget_seconds=budget_seconds,
            max_tokens=500, skip_context_files=True, skip_memory=True,
            skip_background_review=True, save_trajectories=False, cwd=str(root))
        answer = agent.run_conversation(prompt)
        names = _tool_names(answer.get("messages", []))
        result.update(
            completed=answer.get("completed") is True,
            tool_calls=names,
            api_calls=agent.session_api_calls,
            model_recorded=agent.model,
            independent_submissions=state["submissions"],
            final_response=str(answer.get("final_response") or "")[:500],
        )
        result["status"] = "passed" if _passed(answer, names, state["submissions"]) else "failed"
    except (OSError, RuntimeError, ValueError, TypeError, KeyError, TimeoutError) as exc:
        # The independent counter remains the authority even if the model/tool fails.
        result["error"] = f"{type(exc).__name__}: {exc}"
    finally:
        result["independent_submissions"] = state["submissions"]
        result["wall_seconds"] = round(time.monotonic() - started, 2)
        if agent is not None:
            agent.close()
        if db is not None:
            db.close()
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
        (root / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--provider", choices=("custom", "ollama-cloud"), default="custom")
    parser.add_argument("--model")
    parser.add_argument("--budget-seconds", type=int, default=120)
    parser.add_argument("--max-iterations", type=int, default=5)
    args = parser.parse_args()
    model = args.model or (DEFAULT_CLOUD_MODEL if args.provider == "ollama-cloud" else DEFAULT_LOCAL_MODEL)
    result = run_gate(args.root, provider=args.provider, model=model,
        budget_seconds=args.budget_seconds, max_iterations=args.max_iterations)
    print(json.dumps({key: result.get(key) for key in (
        "status", "provider", "model_requested", "tool_calls", "independent_submissions",
        "wall_seconds", "error")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
