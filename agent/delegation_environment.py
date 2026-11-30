"""Hash-only host context for comparing delegated executions before model selection."""

from agent.execution_evidence import digest
from contextlib import contextmanager
from contextvars import ContextVar


_CURRENT = ContextVar("delegation_execution_snapshot", default=None)


def _toolsets(agent):
    enabled, disabled, names = agent.enabled_toolsets, agent.disabled_toolsets, agent.valid_tool_names
    for value in (enabled, disabled):
        if value is not None and (not isinstance(value, (list, tuple)) or not all(isinstance(name, str) for name in value)):
            raise ValueError("Unknown parent toolset selection")
    if not isinstance(names, (set, frozenset, list, tuple)) or not all(isinstance(name, str) for name in names):
        raise ValueError("Unknown parent tool names")
    if not isinstance(agent.tools, list) or not all(isinstance(tool, dict) for tool in agent.tools):
        raise ValueError("Unknown parent tool schemas")
    return {"enabled": sorted(enabled) if enabled is not None else None,
            "disabled": sorted(disabled) if disabled is not None else None, "names": sorted(names)}


def _instruction_prefix(agent):
    stable = agent._cached_system_prompt_static
    ephemeral = agent.ephemeral_system_prompt
    if not isinstance(stable, str) or not stable or (ephemeral is not None and not isinstance(ephemeral, str)):
        raise ValueError("Parent instruction prefix has not been rendered")
    return {"stable": stable, "ephemeral": ephemeral}


def _delegation_context(agent):
    from tools.delegate_capabilities import child_role
    from tools.delegate_tool_progress import _build_child_system_prompt, _resolve_workspace_hint

    role, depth, maximum = child_role(agent)
    # Same task-free scaffold as the child, including explicitly selected workspace
    # instructions. Never render the parent's full prompt or include current task input.
    return _build_child_system_prompt("", None, workspace_path=_resolve_workspace_hint(agent),
                                      role=role, max_spawn_depth=maximum, child_depth=depth)


def execution_snapshot(agent):
    """Absent/unserializable host state is unknown, never an empty equivalent context."""
    from tools.delegate_capabilities import capability_inventory, unknown_capabilities
    unknown = ({"version": 2, "status": "unknown", "sha256": None, "components": {}}, unknown_capabilities())
    try:
        if not isinstance(agent.prefill_messages, list):
            return unknown
        toolsets, prefix = _toolsets(agent), _instruction_prefix(agent)
        capabilities, callable_definitions = capability_inventory(agent)
        components = {"toolsets_sha256": digest(toolsets),
                      "tools_sha256": digest({"visible": agent.tools, "callable": callable_definitions}),
                      "prefill_sha256": digest(agent.prefill_messages),
                      "instruction_prefix_sha256": digest(prefix),
                      "delegation_context_sha256": digest(_delegation_context(agent)),
                      "capabilities_sha256": capabilities["sha256"]}
        environment = {"version": 2, "status": "known", "sha256": digest(components), "components": components}
        capabilities["environment_sha256"] = environment["sha256"]
        return environment, capabilities
    except (AttributeError, KeyError, TypeError, ValueError, OSError, RecursionError):
        return unknown


def execution_environment(agent):
    return execution_snapshot(agent)[0]


@contextmanager
def bound_execution_snapshot(agent, call_id, snapshot):
    token = _CURRENT.set({"owner": agent, "call_id": call_id, "expected": snapshot, "admitted": None})
    try:
        yield
    finally:
        _CURRENT.reset(token)


def admit_execution_snapshot(agent, call_id):
    """One fresh inventory before any child admission; reuse only within this exact owner/call."""
    scope = _CURRENT.get()
    owned = scope is not None and scope["owner"] is agent and scope["call_id"] == call_id
    if owned and scope["admitted"] is not None:
        return scope["admitted"]
    current = execution_snapshot(agent)
    if owned:
        if scope["expected"] is not None and current != scope["expected"]:
            raise ValueError("Delegation execution environment changed before child admission")
        scope["admitted"] = current
    return current
