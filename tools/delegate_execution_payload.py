"""Versioned, bounded execution evidence for lifecycle observers, never a grade."""

import json
import math

from agent.execution_evidence import text_digest, tool_surface


def observation_context(value):
    if value is None:
        return None
    try:
        if not isinstance(value, dict):
            raise ValueError("observation_context must be a JSON object")
        encoded = json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=False)
        if len(encoded.encode()) > 16384:
            raise ValueError("observation_context exceeds 16 KiB")
        return json.loads(encoded)
    except (TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("observation_context must be bounded JSON") from exc


def descriptor(goal, context, *, call_id=None, index=None, opaque=None, profile=None, max_iterations=None,
               effective_context=None, tools=None, planned=None, environment=None, capabilities=None, callable_surface=None, execution_pair=None,
               workspace_execution=None):
    return {"tool_call_id": call_id, "task_index": index, "observation_context": observation_context(opaque),
            "input": {"goal_sha256": text_digest(goal), "context_sha256": text_digest(context)},
            "runtime": {"max_iterations": max_iterations, "worker_profile": profile,
                        "callable_surface": callable_surface,
                        "effective_context_sha256": text_digest(context if effective_context is None else effective_context),
                        **tool_surface(tools), "tools_basis": "configured_surface" if tools is not None else "unknown",
                        **({'workspace_execution': workspace_execution} if workspace_execution is not None else {})},
            "planned": planned, "execution_environment": environment, "execution_capabilities": capabilities,
            **({"execution_pair": execution_pair} if execution_pair is not None else {})}


def _usage(attempts):
    if not attempts or any(row.get("status") != "response" or not isinstance(row.get("usage"), dict) for row in attempts):
        return None
    return {key: _sum_usage(attempts, key)
            for key in ("input_tokens", "output_tokens", "cache_read_tokens", "cache_write_tokens")}


def _sum_usage(attempts, key):
    values = [row["usage"].get(key) for row in attempts]
    return sum(values) if all(type(value) is int and value >= 0 for value in values) else None


def _outcome(result, status, elapsed, attempts):
    from tools.delegation_redaction import redact_child_text
    result = result or {}
    raw = result.get("summary")
    redacted = redact_child_text(raw, force=True) if isinstance(raw, str) else None
    summary = redacted[:16000] if redacted is not None else None
    cost_status = result.get("cost_status", "unknown")
    cost = result.get("cost_usd")
    known_cost = cost_status in {"actual", "estimated", "included"} and type(cost) in (float, int) and math.isfinite(cost) and cost >= 0
    return {"status": status, "exit_reason": result.get("exit_reason"), "answer_verified": False,
            "summary": summary, "summary_sha256": text_digest(summary) if summary is not None else None,
            "summary_bytes": len(summary.encode()) if summary is not None else None,
            "summary_truncated": bool(result.get("summary_truncated") or (redacted is not None and len(redacted) > 16000)),
            "summary_redacted": bool(result.get("summary_redacted") or redacted != raw),
            "duration_ms": max(0, int(elapsed * 1000)) if elapsed is not None else None,
            "usage": _usage(attempts), "cost_usd": cost if known_cost else None,
            "cost_status": cost_status if known_cost else "unknown", "api_calls": result.get("api_calls")}


def payload(metadata, observation, *, evidence=None, result=None, status=None, elapsed=0, stopped=False):
    observation = observation or {}
    evidence = evidence or {"attempts": [], "truncated": False, "provenance": "unknown"}
    attempts = evidence["attempts"]
    runtime = {"kind": metadata["worker_kind"], **observation.get("runtime", {})}
    if evidence.get("callable_surface") is not None:
        runtime["callable_surface"] = evidence["callable_surface"]
    if attempts:
        runtime.update({key: attempts[-1].get(key) for key in ("tools", "tools_schema_sha256")}, tools_basis="observed_request")
    return {"version": 1, "identity": {key: metadata[key] for key in (
                "parent_session_id", "worker_id", "child_session_id")}
            | {"tool_call_id": observation.get("tool_call_id"), "task_index": observation.get("task_index")},
            "observation_context": observation.get("observation_context"), "input": observation.get("input"),
            "execution_environment": observation.get("execution_environment"),
            "execution_capabilities": observation.get("execution_capabilities"),
            **({"execution_pair": observation["execution_pair"]} if observation.get("execution_pair") is not None else {}),
            **({'workspace_delivery': result['workspace_delivery']} if stopped and result and result.get('workspace_delivery') else {}),
            "runtime": runtime, "route": {"planned": observation.get("planned") or {
                "model": metadata.get("model"), "provider": metadata.get("provider")},
                **{key: value for key, value in evidence.items() if key != "callable_surface"}},
            "outcome": _outcome(result, status, elapsed, attempts) if stopped else None}
