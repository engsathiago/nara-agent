"""Host capabilities follow registry availability and the real child-profile resolver."""

from types import SimpleNamespace

import pytest


def _schema(name):
    return {"type": "function", "function": {"name": name, "description": "Fixture operation",
            "parameters": {"type": "object", "properties": {}}}}


@pytest.fixture
def host(monkeypatch):
    import model_tools
    import toolsets
    from tools.registry import ToolRegistry
    registry = ToolRegistry()
    for name, group in (("allowed_read", "probe-read"), ("hidden_read", "probe-read"),
                        ("disabled_write", "probe-write"), ("mcp__probe__ping", "mcp-probe"), ("memory", "memory")):
        registry.register(name=name, toolset=group, schema=_schema(name)["function"], handler=lambda *_a, **_kw: "fixture")
    registry.register_toolset_alias("probealias", "mcp-probe")
    monkeypatch.setattr("tools.registry.registry", registry)
    monkeypatch.setattr(model_tools, "registry", registry)
    model_tools._clear_tool_defs_cache()
    monkeypatch.setitem(toolsets.TOOLSETS, "probe-read", {"tools": ["allowed_read", "hidden_read"]})
    monkeypatch.setitem(toolsets.TOOLSETS, "probe-write", {"tools": ["disabled_write"]})
    monkeypatch.setitem(toolsets.TOOLSETS, "probe-composite", {"includes": ["probe-read", "probe-write", "memory"]})
    monkeypatch.setattr("tools.delegate_tool._get_orchestrator_enabled", lambda: False)
    parent = SimpleNamespace(enabled_toolsets=["probe-composite", "probealias"], disabled_toolsets=["probe-write"],
        valid_tool_names={"allowed_read", "mcp__probe__ping", "memory"},
        tools=[_schema(name) for name in ("allowed_read", "mcp__probe__ping", "memory")],
        prefill_messages=[], _cached_system_prompt_static="Stable instructions", ephemeral_system_prompt=None,
        platform="cli", side_agent=False)
    yield parent, registry
    model_tools._clear_tool_defs_cache()


def test_composite_disabled_alias_and_hidden_registry_tools_match_child_resolver(host):
    import model_tools
    from agent.delegation_environment import execution_snapshot
    parent, _registry = host
    before = list(model_tools._last_resolved_tool_names)
    environment, capabilities = execution_snapshot(parent)
    assert environment["status"] == capabilities["status"] == "known"
    assert environment["version"] == 2
    assert capabilities["toolsets"]["probe-read"] == ["allowed_read"]
    assert capabilities["toolsets"]["probe-write"] == []
    assert capabilities["toolsets"]["probealias"] == ["mcp__probe__ping"]
    assert "mcp-probe" not in capabilities["toolsets"]  # strict core resolver does not expand parent aliases
    assert capabilities["tools"] == ["allowed_read", "mcp__probe__ping"]
    assert capabilities["default_tools"] == capabilities["tools"]
    assert "memory" not in capabilities["tools"] and "hidden_read" not in capabilities["tools"]
    assert environment["components"]["capabilities_sha256"] == capabilities["sha256"]
    assert capabilities["environment_sha256"] == environment["sha256"]
    assert model_tools._last_resolved_tool_names == before


def test_only_admitted_tool_call_bridge_exposes_available_scoped_catalog(host):
    from agent.delegation_environment import execution_snapshot
    from tools.delegate_capabilities import callable_surface
    parent, registry = host
    parent.tools = [_schema("tool_call")]
    parent.valid_tool_names = {"tool_call"}
    first_env, first = execution_snapshot(parent)
    assert first["toolsets"]["probe-read"] == ["allowed_read", "hidden_read"]
    assert "hidden_read" in callable_surface(parent)["tools"]
    registry.deregister("hidden_read")
    next_env, changed = execution_snapshot(parent)
    assert changed["toolsets"]["probe-read"] == ["allowed_read"]
    assert next_env["sha256"] != first_env["sha256"]
    assert "disabled_write" not in changed["tools"]
    parent.tools, parent.valid_tool_names = [_schema("allowed_read")], {"allowed_read"}
    assert callable_surface(parent)["tools"] == ["allowed_read"]


def test_known_empty_is_not_unknown_or_full_catalog(host):
    from agent.delegation_environment import execution_snapshot
    parent, _registry = host
    parent.tools, parent.valid_tool_names = [], set()
    environment, capabilities = execution_snapshot(parent)
    assert environment["status"] == capabilities["status"] == "known"
    assert capabilities["tools"] == capabilities["default_tools"] == []
    assert capabilities["toolsets"]["probe-read"] == []
    del parent.valid_tool_names
    environment, capabilities = execution_snapshot(parent)
    assert environment["status"] == capabilities["status"] == "unknown"
    assert capabilities["sha256"] is None and capabilities["toolsets"] == {}


def test_snapshot_scope_is_owner_and_call_bound_and_resets_after_error(host):
    from agent.delegation_environment import execution_snapshot, bound_execution_snapshot, admit_execution_snapshot
    parent, registry = host
    original = execution_snapshot(parent)
    with pytest.raises(RuntimeError, match="cancel fixture"):
        with bound_execution_snapshot(parent, "first", original):
            assert admit_execution_snapshot(parent, "first") == original
            registry.deregister("allowed_read")
            assert admit_execution_snapshot(parent, "different-call") != original
            raise RuntimeError("cancel fixture")
    assert admit_execution_snapshot(parent, "first") != original
    with bound_execution_snapshot(parent, "first", original):
        with pytest.raises(ValueError, match="changed before child admission"):
            admit_execution_snapshot(parent, "first")
