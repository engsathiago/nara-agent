"""Host-observed child capabilities, using the same resolver as child construction."""

import json
from types import SimpleNamespace

from agent.execution_evidence import digest


MAX_TOOLSETS = 128
MAX_TOOLS = 512
MAX_BYTES = 65536


def child_role(parent):
    from tools.delegate_tool import _get_max_spawn_depth, _get_orchestrator_enabled
    depth = getattr(parent, "_delegate_depth", 0) + 1
    maximum = _get_max_spawn_depth()
    return ("orchestrator" if _get_orchestrator_enabled() and depth < maximum else "leaf", depth, maximum)


def unknown_capabilities():
    return {"version": 1, "status": "unknown", "role": None, "tools": [], "toolsets": {},
            "default_tools": [], "sha256": None, "environment_sha256": None}


def _parent_catalog(parent):
    import model_tools
    from toolsets import agent_tool_drops
    from tools.delegate_tool_results import preserve_tool_resolution
    from tools.tool_search import TOOL_CALL_NAME

    visible = {row["function"]["name"] for row in parent.tools}
    if visible != set(parent.valid_tool_names):
        raise ValueError("Parent schemas and admitted tool names differ")
    with preserve_tool_resolution():
        definitions = model_tools.get_tool_definitions(enabled_toolsets=parent.enabled_toolsets,
            disabled_toolsets=parent.disabled_toolsets, quiet_mode=True, skip_tool_search_assembly=True) or []
    # The actual bridge resolves this same uncollapsed session-scoped catalog.
    # Without an admitted bridge, installed-but-hidden tools are not capabilities.
    return [row for row in definitions if row["function"]["name"] not in agent_tool_drops(parent)
            and (TOOL_CALL_NAME in visible or row["function"]["name"] in visible)]


def _resolved(parent, requested, role, available):
    import model_tools
    from toolsets import agent_tool_drops, session_disabled_toolsets
    from tools.delegate_tool_toolsets import _resolve_child_toolsets
    enabled, disabled = _resolve_child_toolsets(parent, requested, role, strict_profile=requested is not None)
    disabled = session_disabled_toolsets(disabled, "subagent")
    selected = model_tools._select_tool_names(enabled, disabled, quiet_mode=True)
    drops = agent_tool_drops(SimpleNamespace(side_agent=True, platform="subagent"))
    return sorted(selected & available - drops)


def _bounded(payload):
    names = set(payload["tools"]) | set(payload["toolsets"])
    if (len(payload["tools"]) > MAX_TOOLS or len(payload["toolsets"]) > MAX_TOOLSETS
            or any(not isinstance(name, str) or not name or len(name) > 128 for name in names)
            or len(json.dumps({**payload, "sha256": "0" * 64, "environment_sha256": "0" * 64}, ensure_ascii=False).encode()) > MAX_BYTES):
        raise ValueError("Capability snapshot exceeds bounds")
    return payload


def capability_inventory(parent):
    """Return a names-only contract and schemas for hashing, never publish raw schemas here."""
    from toolsets import get_toolset_names
    from tools.registry import registry
    role, _, _ = child_role(parent)
    definitions = _parent_catalog(parent)
    available = {row["function"]["name"] for row in definitions}
    choices = set(get_toolset_names()) | set(registry.get_registered_toolset_aliases())
    choices.update(parent.enabled_toolsets or [])
    toolsets = {}
    for name in sorted(choices):
        try:
            toolsets[name] = _resolved(parent, [name], role, available)
        except ValueError:
            continue  # The real strict-profile resolver refuses this toolset.
    # Orchestrator delegation is an explicit role grant in the canonical resolver,
    # not inherited parent authority; strict profiles never receive that grant.
    granted = registry.get_definitions({"delegate_task"}, quiet=True) if role == "orchestrator" else []
    defaults = _resolved(parent, None, role, available | {row["function"]["name"] for row in granted})
    tools = sorted(set(defaults).union(*(set(names) for names in toolsets.values())))
    payload = _bounded({"version": 1, "status": "known", "role": role, "tools": tools,
                        "toolsets": toolsets, "default_tools": defaults})
    return {**payload, "sha256": digest(payload), "environment_sha256": None}, definitions + granted


def callable_surface(agent):
    """Actual child's callable catalog, without resolving profiles for grandchildren."""
    unknown = {"status": "unknown", "tools": [], "tools_schema_sha256": None}
    try:
        definitions = _parent_catalog(agent)
        names = sorted({row["function"]["name"] for row in definitions})
        if len(names) > MAX_TOOLS or any(not name or len(name) > 128 for name in names):
            return unknown
        surface = {"status": "known", "tools": names, "tools_schema_sha256": digest(definitions)}
        return surface if len(json.dumps(surface, ensure_ascii=False).encode()) <= MAX_BYTES else unknown
    except (AttributeError, KeyError, TypeError, ValueError, OSError, RecursionError):
        return unknown
