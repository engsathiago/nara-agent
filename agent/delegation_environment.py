"""Hash-only host context for comparing delegated executions before model selection."""

from agent.execution_evidence import digest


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
    from tools.delegate_tool import _get_max_spawn_depth, _get_orchestrator_enabled
    from tools.delegate_tool_progress import _build_child_system_prompt, _resolve_workspace_hint

    depth = getattr(agent, "_delegate_depth", 0) + 1
    maximum = _get_max_spawn_depth()
    role = "orchestrator" if _get_orchestrator_enabled() and depth < maximum else "leaf"
    # Same task-free scaffold as the child, including explicitly selected workspace
    # instructions. Never render the parent's full prompt or include current task input.
    return _build_child_system_prompt("", None, workspace_path=_resolve_workspace_hint(agent),
                                      role=role, max_spawn_depth=maximum, child_depth=depth)


def execution_environment(agent):
    """Absent/unserializable host state is unknown, never an empty equivalent context."""
    unknown = {"version": 1, "status": "unknown", "sha256": None, "components": {}}
    try:
        if not isinstance(agent.prefill_messages, list):
            return unknown
        components = {"toolsets_sha256": digest(_toolsets(agent)), "tools_sha256": digest(agent.tools),
                      "prefill_sha256": digest(agent.prefill_messages),
                      "instruction_prefix_sha256": digest(_instruction_prefix(agent)),
                      "delegation_context_sha256": digest(_delegation_context(agent))}
        return {"version": 1, "status": "known", "sha256": digest(components), "components": components}
    except (AttributeError, TypeError, ValueError, OSError, RecursionError):
        return unknown
