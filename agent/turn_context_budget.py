"""Bind a plugin's explicit request-cost claim before model inference."""

from __future__ import annotations

from typing import Any


def admit_pre_llm_budget(agent: Any, results: list[Any], blocks: list[str] | None) -> None:
    if blocks is None or blocks:
        return
    claims = [item["request_cost_budget"] for item in results
              if isinstance(item, dict) and "request_cost_budget" in item]
    if not claims:
        return
    from agent.request_cost_budget import RequestCostBudgetError, activate_mission_budget_claim
    try:
        if len(claims) != 1:
            raise RequestCostBudgetError("ambiguous mission cost claim")
        activate_mission_budget_claim(agent, claims[0])
    except RequestCostBudgetError as exc:
        blocks.append(f"Mission cost admission unavailable: {exc}")


def bind_tool_result_budgets(agent: Any, rows: list[Any]) -> None:
    """Bind cost claims returned by normal tool calls before the next model request."""
    from agent.request_cost_budget import activate_pre_llm_tool_budget

    for row in rows:
        if isinstance(row, dict) and row.get("role") == "tool":
            activate_pre_llm_tool_budget(agent, row.get("content"))
