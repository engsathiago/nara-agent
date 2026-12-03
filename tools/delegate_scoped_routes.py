"""Trusted delegation routes use the existing scoped terminal supervisor and journal."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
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
    workspace = isinstance(spec, dict) and spec.get('version') == 2
    if workspace:
        from tools.delegate_workspace_contract import workspace_spec
        workspace_spec(spec)
    elif (not isinstance(spec, dict) or set(spec) != {"version", "backend", "memory_ids", "terminal"}
            or type(spec["version"]) is not int or spec["version"] != 1 or spec["backend"] != "ollama-local-terminal"):
        raise ValueError("Scoped execution requires the version 1 terminal contract")
    ids = spec["memory_ids"]
    if (not isinstance(ids, list) or not (0 if workspace else 1) <= len(ids) <= 32
            or not all(isinstance(key, str) and 0 < len(key) <= 128 for key in ids)
            or len(set(ids)) != len(ids)):
        raise ValueError("Scoped execution requires 1 to 32 distinct memory IDs")
    validate_terminal(spec["terminal"])
    if workspace:
        _workspace_profile(parent, profile)
    elif not profile or profile["toolsets"] != ["terminal"]:
        raise ValueError("Scoped execution requires a terminal-only worker_profile")
    if not workspace:
        _, disabled = _resolve_child_toolsets(parent, ["terminal"], "leaf", strict_profile=True)
        if "terminal" in disabled or "terminal" not in getattr(parent, "valid_tool_names", set()):
            raise ValueError("Scoped execution requires the parent's terminal capability")
    if workspace and spec['backend'] == 'ollama-cloud-workspace':
        _cloud_workspace_route(route)
        creds = {'model': route['model'], 'provider': 'ollama-cloud'}
        return TaskRoute(creds, route, backend=backend, worker_profile=profile,
                         scoped_execution=dict(spec))
    port = _local_route(route)
    creds = _credential_bundle(route["model"], "custom", route["base_url"], "no-key-required", "chat_completions", {})
    return TaskRoute(creds, route, backend=backend, worker_profile=profile,
                     scoped_execution={**spec, "port": port})


def _workspace_profile(parent, profile):
    from tools.delegate_capabilities import _parent_catalog, _resolved
    from tools.delegate_workspace_contract import PROFILES
    requested = tuple(profile['toolsets']) if profile else ()
    if requested not in PROFILES:
        raise ValueError('Workspace profile must be file, terminal, or file+terminal')
    available = {row['function']['name'] for row in _parent_catalog(parent)}
    inherited = set(_resolved(parent, list(requested), 'leaf', available))
    if not PROFILES[requested] <= inherited:
        raise ValueError('Workspace profile requires tools unavailable to its parent')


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


def _cloud_workspace_route(route):
    from agent.secret_scope import get_secret_str

    model = route.get('model')
    allowed = {'provider', 'model', 'base_url', 'api_mode', 'worker_profile', 'scoped_execution',
               'observation_context', 'execution_pair', 'label'}
    if (set(route) - allowed or route.get('provider') != 'ollama-cloud'
            or route.get('base_url') != 'https://ollama.com/v1'
            or 'api_key' in route or route.get('api_mode') not in (None, 'chat_completions')
            or not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9_.-]+:cloud', model)
            or any(route.get(key) for key in ('profile', 'fallback_providers', 'request_overrides',
                                             'reasoning_effort', 'service_tier'))):
        raise ValueError('Scoped cloud workspace requires a keyless Ollama Cloud route and exact endpoint')
    if not get_secret_str('OLLAMA_API_KEY', '').strip():
        raise ValueError('Scoped cloud workspace requires OLLAMA_API_KEY in the owning profile')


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
    if task.get("role") not in (None, "leaf") or task.get("toolsets") not in (None, route.worker_profile['toolsets']):
        raise ValueError("Scoped tasks require leaf role and their authorized tool profile")
    goal, instructions = task["goal"], task.get("context") or ""
    if not isinstance(goal, str) or len(goal) > 16000 or not isinstance(instructions, str) or len(instructions) > 32000:
        raise ValueError("Scoped goal/context exceed their 16000/32000 character limits")
    return {"goal": goal, "instructions": instructions, "model": route.creds["model"],
            "steps": min(steps, route.worker_profile["max_iterations"], 8),
            "execution": route.scoped_execution, "route": route.report(), "observation_context": route.observation_context,
            "worker_profile": route.worker_profile, "provider": route.creds["provider"],
            **({"execution_pair": route.execution_pair} if route.execution_pair is not None else {})}


def _execute(index, plan, parent, home, journal, snapshot=None, provider=None, config=None):
    from tools.delegate_memory_journal import deliver_receipt
    from tools.delegate_memory_reader import MemoryBroker
    spec = plan["execution"]
    prior = journal.existing(index, claim=True)
    broker = MemoryBroker(home, lambda: parent.is_interrupted is True, snapshot=snapshot if prior is None else None)
    if prior is not None and spec['version'] == 2:
        from tools.delegate_workspace_delivery import replay_workspace
        result = replay_workspace(broker, parent, plan, journal, index, provider, config, prior)
    elif prior is not None:
        try:
            result = deliver_receipt(broker, parent.session_id, plan["goal"], spec["memory_ids"], prior)
        except (OSError, ValueError, sqlite3.Error):
            result = {"status": "error", "error": "Stored worker evidence is unavailable", "new_api_calls": 0}
    else:
        result = _run_plan(broker, parent, plan, index=index, call_id=journal.key[1],
                           journal=journal, provider=provider, config=config)
        if result.get('delivery_status') not in {'pending', 'pending_observation'}:
            journal.finish(index, result)
    return {"task_index": index, 'route': plan['route'], 'execution_backend': spec['backend'], **result,
            **({"execution_pair": plan["execution_pair"]} if "execution_pair" in plan else {})}


def _run_plan(broker, parent, plan, *, index, call_id, journal=None, provider=None, config=None):
    from tools.delegate_scoped_terminal import run_terminal_worker
    from tools.delegate_execution_observer import observe_execution
    from tools.delegate_execution_payload import descriptor
    from agent.delegation_environment import admit_execution_snapshot
    environment, capabilities = admit_execution_snapshot(parent, call_id)

    spec = plan["execution"]
    grant = broker.issue(parent.session_id, plan["goal"], spec["memory_ids"])
    event_sink = None
    if spec['version'] == 2:
        from tools.delegate_workspace_events import WorkspaceEvents
        event_sink = WorkspaceEvents(journal, index)
    def run():
        if spec['version'] == 2:
            from tools.delegate_workspace_delivery import run_workspace_plan
            if spec['backend'] == 'ollama-cloud-workspace':
                from agent.secret_scope import get_secret_str
                key = get_secret_str('OLLAMA_API_KEY', '').strip()
                if not key:
                    raise ValueError('Scoped cloud workspace credential disappeared before execution')
                connection = {'provider': 'ollama-cloud', 'base_url': 'https://ollama.com/v1', 'api_key': key}
                return run_workspace_plan(broker, parent, plan, grant, journal, index, provider, config,
                                          model_connection=connection)
            return run_workspace_plan(broker, parent, plan, grant, journal, index, provider, config)
        return run_terminal_worker(broker, grant, plan['model'], plan['steps'], spec['terminal'],
                                   spec['port'], instructions=plan['instructions'])
    try:
        result = observe_execution(
            run,
            parent, worker_id=grant.worker_id, session_id=None, model=plan["model"],
            provider='ollama-cloud' if spec['backend'] == 'ollama-cloud-workspace' else 'ollama-local-terminal',
            kind="scoped_memory", event_sink=event_sink,
            observation=descriptor(plan["goal"], plan["instructions"], call_id=call_id, index=index,
                opaque=plan["observation_context"], profile=plan["worker_profile"], max_iterations=plan["steps"],
                environment=environment, capabilities=capabilities, execution_pair=plan.get("execution_pair"),
                planned={"model": plan["model"], "provider": plan["provider"]},
                workspace_execution=_workspace_evidence(plan)))
        return {**result, "route": plan["route"], "execution_backend": spec["backend"]}
    finally:
        broker.revoke(grant)


def _workspace_evidence(plan):
    from agent.execution_evidence import digest
    spec = plan['execution']
    if spec['version'] != 2:
        return None
    return {'version': 1, 'input_manifest_sha256': spec['workspace']['input_manifest_sha256'],
            'output_contract_sha256': digest(spec['workspace']['output_contract']), 'budgets': spec['budgets']}


def _dispatch(parent, home, plans, call_id, max_children, config=None):
    from tools.delegate_memory_journal import WorkerJournal
    from agent.delegation_environment import admit_execution_snapshot
    admit_execution_snapshot(parent, call_id)

    # Preserve existing envelope signatures when no observation context was supplied.
    frozen = [{key: value for key, value in plan.items() if key not in {"provider", "worker_profile", "observation_context"}}
              if plan.get("observation_context") is None else plan for plan in plans]
    journal = WorkerJournal(home, parent.session_id, call_id, [(p["goal"], p["execution"]["memory_ids"]) for p in plans],
                            None, None, execution={"routed_terminal": frozen})
    from tools.delegate_execution_pair import prepare_snapshots, admit_pending
    with ExitStack() as locks:
        busy = {index for index, plan in enumerate(plans) if plan['execution']['version'] == 2
                and not locks.enter_context(journal.workspace_lock(index))}
        plans, snapshots = prepare_snapshots(plans, journal, home, parent)
        if refusal := admit_pending(parent, plans, journal, skip_indices=busy):
            return tool_error(refusal, worker_api_calls=0)
        return _dispatch_admitted(parent, home, plans, journal, max_children, config, snapshots, busy)


def _dispatch_admitted(parent, home, plans, journal, max_children, config, snapshots, busy):
    provider = None
    if any(plan['execution']['version'] == 2 for plan in plans):
        from tools.delegate_tool_routes import _active_provider
        provider = _active_provider(config)
    with ThreadPoolExecutor(max_workers=min(max_children, len(plans)), thread_name_prefix="scoped-route") as pool:
        futures = [None if index in busy else pool.submit(copy_context().run, _execute, index, plan, parent, home, journal, snapshots.get(index), provider, config)
                   for index, plan in enumerate(plans)]
        results = []
        for index, future in enumerate(futures):
            if future is None:
                results.append({'task_index': index, 'status': 'in_progress', 'api_calls': 0, 'new_api_calls': 0,
                                'error': 'Workspace execution or recovery is owned by another supervisor'})
                continue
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
        return _dispatch(parent, home, plans, call_id, max_children, cfg)
    except (OSError, ValueError, RuntimeError, sqlite3.Error, http.client.HTTPException) as exc:
        return tool_error(str(exc), worker_api_calls=0)
