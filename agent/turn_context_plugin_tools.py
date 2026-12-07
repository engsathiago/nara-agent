"""Dispatch an opt-in pre-inference tool suggested by a lifecycle hook."""

from __future__ import annotations

import hashlib
from typing import Any


def durable_input_ref(user_row: dict[str, Any] | None) -> str:
    if not user_row:
        return ""
    if user_row.get("platform_message_id"):
        return f"platform:{user_row['platform_message_id']}"
    if isinstance(user_row.get("_row_id"), int):
        return f"row:{user_row['_row_id']}"
    return ""


def run_pre_llm_tool(
    agent: Any, proposal: dict[str, Any], *, user_message: str, turn_id: str,
    task_id: str, user_row: dict[str, Any],
) -> str:
    from agent.context_compressor import user_originated_turn_view
    from model_tools import get_tool_definitions, handle_function_call
    from tools.registry import registry
    from tools.tool_search import session_tool_names
    from tools.tool_search_validation import validate_deferred_call_args

    # Gateway admissions carry their stable inbound ID. Local staged inputs
    # carry a durable transcript row. Skip synthesized and ad-hoc input.
    if user_originated_turn_view(user_row) is None:
        return ""
    input_ref = durable_input_ref(user_row)
    if not input_ref:
        return ""

    name, arguments = proposal.get("name"), proposal.get("arguments")
    if not isinstance(name, str) or not isinstance(arguments, dict):
        return ""
    entry = registry.get_entry(name)
    if entry is None or not entry.allow_pre_llm_call:
        return ""

    # Respect both the frozen surface and the uncollapsed Tool Search grant.
    visible = getattr(agent, "valid_tool_names", ()) or ()
    if name not in visible and "tool_call" not in visible:
        return ""
    enabled, disabled = agent.enabled_toolsets, agent.disabled_toolsets
    scoped = get_tool_definitions(
        enabled_toolsets=enabled, disabled_toolsets=disabled,
        quiet_mode=True, skip_tool_search_assembly=True,
    )
    if name not in session_tool_names(scoped) or validate_deferred_call_args(name, arguments):
        return ""

    digest = hashlib.sha256(f"{name}\0{input_ref}".encode()).hexdigest()
    result = handle_function_call(
        name, arguments, session_id=agent.session_id, task_id=task_id, turn_id=turn_id,
        tool_call_id=f"pre-llm:{digest}", user_task=user_message,
        durable_input_ref=input_ref,
        enabled_toolsets=enabled, disabled_toolsets=disabled, enabled_tools=list(visible),
    )
    from agent.request_cost_budget import activate_pre_llm_tool_budget
    activate_pre_llm_tool_budget(agent, result)
    return (f"[Nara executed {name} for this turn before inference.]\n"
            f"{result}\n"
            "Use this result to reply to the user. Do not repeat the tool call.")
