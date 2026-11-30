"""Trusted delegation routes use the existing scoped terminal supervisor and journal."""

from concurrent.futures import ThreadPoolExecutor
from contextvars import copy_context
import http.client
from pathlib import Path
import re
import sqlite3

from tools.registry import tool_error, tool_result


def resolve_scoped_route(route, parent, backend, profile):
    from tools.delegate_tool_routes import TaskRoute
    from tools.delegate_tool_config import _credential_bundle
    from tools.delegate_tool_toolsets import _resolve_child_toolsets
    from tools.delegate_scoped_terminal import validate_terminal

    spec = route["scoped_execution"]
    if (not isinstance(spec, dict) or set(spec) != {"version", "backend", "memory_ids", "terminal"}
            or type(spec["version"]) is not int or spec["version"] != 1
            or spec["backend"] != "ollama-local-terminal"):
        raise ValueError("Scoped execution requires the version 1 terminal contract")
    ids = spec["memory_ids"]
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 32
            or not all(isinstance(key, str) and 0 < len(key) <= 128 for key in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Scoped execution requires 1 to 32 distinct memory IDs")
    validate_terminal(spec["terminal"])
    if not profile or profile["toolsets"] != ["terminal"]:
        raise ValueError("Scoped execution requires a terminal-only worker_profile")
    _, disabled = _resolve_child_toolsets(parent, ["terminal"], "leaf", strict_profile=True)
    if "terminal" in disabled or "terminal" not in getattr(parent, "valid_tool_names", set()):
        raise ValueError("Scoped execution requires the parent's terminal capability")
    port = _local_route(route)
    creds = _credential_bundle(route["model"], "custom", route["base_url"], "no-key-required", "chat_completions", {})
    return TaskRoute(creds, route, backend=backend, worker_profile=profile,
                     scoped_execution={**spec, "port": port})


def _local_route(route):
    if route.get("provider") not in {"custom", "ollama"} or route.get("api_key") not in (None, "no-key-required"):
        raise ValueError("Scoped execution requires an explicit local provider without credentials")
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})/v1", str(route.get("base_url", "")))
    if not match or not 1 <= int(match[1]) <= 65535:
        raise ValueError("Scoped execution requires http://127.0.0.1:<port>/v1")
    model = route.get("model")
    if (not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.-]+(?::[A-Za-z0-9_.-]+)?", model)
            or "cloud" in model.lower()):
        raise ValueError("Scoped execution requires a local Ollama model")
    if route.get("api_mode") not in (None, "chat_completions") or any(route.get(key) for key in (
            "profile", "fallback_providers", "request_overrides", "reasoning_effort", "service_tier")):
        raise ValueError("Scoped execution cannot inherit profile, fallback, request or reasoning overrides")
    return int(match[1])


def _plans(parent, tasks, routes, cfg, context, images, output_schema, role, background):
    from nara_constants import get_nara_home

    if any(route.error or route.scoped_execution is None for route in routes):
        raise ValueError("Scoped batches cannot mix conventional, refused and scoped routes")
    if images or output_schema is not None or role != "leaf":
        raise ValueError("Scoped routes require leaf tasks without images or output_schema")
    _require_joined(parent, background)
    if context and (len(tasks) != 1 or tasks[0].get("context") != context):
        raise ValueError("Put scoped instructions in each task context; shared batch context is unsupported")
    if any(cfg.get(key) for key in ("fallback_providers", "request_overrides", "profile")):
        raise ValueError("Scoped routes cannot inherit delegation fallback, overrides or profiles")
    home = get_nara_home().resolve()
    db_path = getattr(getattr(parent, "_session_db", None), "db_path", None)
    if not isinstance(db_path, (str, Path)) or Path(db_path).resolve() != home / "state.db":
        raise ValueError("Scoped parent profile not verified")
    steps = cfg.get("max_iterations", 8)
    if type(steps) is not int or steps < 1:
        raise ValueError("Scoped max_iterations must be positive")
    from tools.delegate_execution_pair import validate_pairs
    plans = [_plan(task, route, steps) for task, route in zip(tasks, routes)]
    validate_pairs(plans)
    return home, plans


def _require_joined(parent, background):
    from tools.delegate_tool import session_joins_delegation
    from tools.delegate_tool_dispatch import _capture_origin, _resolve_async_wake_sid

    if not background or session_joins_delegation(parent):
        return
    origin = _capture_origin()
    wake = _resolve_async_wake_sid(origin[0], origin[4], getattr(parent, "_oneshot_session", None) is True)
    if wake is not None:
        raise ValueError("Scoped terminal requires joined delivery: use a one-shot or an inline delegation session")


def _plan(task, route, steps):
    if any(task.get(key) is not None for key in ("images", "output_schema", "group", "acp_command", "acp_args")):
        raise ValueError("Scoped tasks do not support images, schemas, groups or command overrides")
    if task.get("role") not in (None, "leaf") or task.get("toolsets") not in (None, ["terminal"]):
        raise ValueError("Scoped tasks require leaf role and terminal-only tools")
    goal, instructions = task["goal"], task.get("context") or ""
    if not isinstance(goal, str) or len(goal) > 16000 or not isinstance(instructions, str) or len(instructions) > 32000:
        raise ValueError("Scoped goal/context exceed their 16000/32000 character limits")
    return {"goal": goal, "instructions": instructions, "model": route.creds["model"],
            "steps": min(steps, route.worker_profile["max_iterations"], 8),
            "execution": route.scoped_execution, "route": route.report(), "observation_context": route.observation_context,
            "worker_profile": route.worker_profile, "provider": route.creds["provider"],
            **({"execution_pair": route.execution_pair} if route.execution_pair is not None else {})}


def _execute(index, plan, parent, home, journal, snapshot=None):
    from tools.delegate_memory_journal import deliver_receipt
    from tools.delegate_memory_reader import MemoryBroker
    spec = plan["execution"]
    prior = journal.existing(index, claim=True)
    broker = MemoryBroker(home, lambda: parent.is_interrupted is True, snapshot=snapshot if prior is None else None)
    if prior is not None:
        try:
            result = deliver_receipt(broker, parent.session_id, plan["goal"], spec["memory_ids"], prior)
        except (OSError, ValueError, sqlite3.Error):
            result = {"status": "error", "error": "Stored worker evidence is unavailable", "new_api_calls": 0}
    else:
        result = _run_plan(broker, parent, plan, index=index, call_id=journal.key[1])
        journal.finish(index, result)
    return {"task_index": index, **result,
            **({"execution_pair": plan["execution_pair"]} if "execution_pair" in plan else {})}


def _run_plan(broker, parent, plan, *, index, call_id):
    from tools.delegate_scoped_terminal import run_terminal_worker
    from tools.delegate_execution_observer import observe_execution
    from tools.delegate_execution_payload import descriptor
    from agent.delegation_environment import admit_execution_snapshot
    environment, capabilities = admit_execution_snapshot(parent, call_id)

    spec = plan["execution"]
    grant = broker.issue(parent.session_id, plan["goal"], spec["memory_ids"])
    try:
        result = observe_execution(
            lambda: run_terminal_worker(broker, grant, plan["model"], plan["steps"], spec["terminal"],
                                        spec["port"], instructions=plan["instructions"]),
            parent, worker_id=grant.worker_id, session_id=None, model=plan["model"],
            provider="ollama-local-terminal", kind="scoped_memory",
            observation=descriptor(plan["goal"], plan["instructions"], call_id=call_id, index=index,
                opaque=plan["observation_context"], profile=plan["worker_profile"], max_iterations=plan["steps"],
                environment=environment, capabilities=capabilities, execution_pair=plan.get("execution_pair"),
                planned={"model": plan["model"], "provider": plan["provider"]}))
        return {**result, "route": plan["route"], "execution_backend": spec["backend"]}
    finally:
        broker.revoke(grant)


def _dispatch(parent, home, plans, call_id, max_children):
    from tools.delegate_memory_reader import _verify_model
    from tools.delegate_memory_journal import WorkerJournal
    from tools.delegate_tool import _oneshot_spawn_budget
    from agent.delegation_environment import admit_execution_snapshot
    admit_execution_snapshot(parent, call_id)

    # Preserve existing envelope signatures when no observation context was supplied.
    frozen = [{key: value for key, value in plan.items() if key not in {"provider", "worker_profile", "observation_context"}}
              if plan.get("observation_context") is None else plan for plan in plans]
    journal = WorkerJournal(home, parent.session_id, call_id, [(p["goal"], p["execution"]["memory_ids"]) for p in plans],
                            None, None, execution={"routed_terminal": frozen})
    from tools.delegate_execution_pair import prepare_snapshots
    plans, snapshots = prepare_snapshots(plans, journal, home, parent)
    pending = [p for index, p in enumerate(plans) if journal.existing(index) is None]
    # Probe every pending selected local route before any worker is admitted.
    for model, port in sorted({(p["model"], p["execution"]["port"]) for p in pending}):
        _verify_model(model, port=port)
    if pending and (refusal := _oneshot_spawn_budget(parent, len(pending))):
        return tool_error(refusal, worker_api_calls=0)
    with ThreadPoolExecutor(max_workers=min(max_children, len(plans)), thread_name_prefix="scoped-route") as pool:
        futures = [pool.submit(copy_context().run, _execute, index, plan, parent, home, journal, snapshots.get(index))
                   for index, plan in enumerate(plans)]
        results = []
        for index, future in enumerate(futures):
            try:
                results.append(future.result())
            except (OSError, ValueError, RuntimeError, sqlite3.Error, http.client.HTTPException):
                results.append({"task_index": index, "status": "indeterminate", "api_calls": None,
                                "inference_status": "unknown", "error": "Scoped execution receipt unavailable",
                                **({"execution_pair": plans[index]["execution_pair"]} if "execution_pair" in plans[index] else {})})
    if any(not row.get("replayed") and row.get("api_calls") != 0 and row.get("new_api_calls") != 0 for row in results):
        from tools.delegate_tool_results import _rollup_children_cost
        _rollup_children_cost(parent, 0.0, unknown_child=True)
    return tool_result(results=results)


def run_routed_scoped(parent, tasks, routes, cfg, *, call_id, context, images, output_schema, role, background, max_children):
    if cfg.get("max_worker_cost_usd") is not None:
        from tools.delegate_tool_config import worker_cost_refusal
        return worker_cost_refusal(cfg["max_worker_cost_usd"])
    try:
        home, plans = _plans(parent, tasks, routes, cfg, context, images, output_schema, role, background)
        return _dispatch(parent, home, plans, call_id, max_children)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, http.client.HTTPException) as exc:
        return tool_error(str(exc), worker_api_calls=0)
