"""Frozen Mission Control cost caps for owner-admitted Kanban workers."""

from pathlib import Path

from agent.request_cost_budget import RequestCostBudgetError, _contracts, _endpoint, _amount
from decimal import ROUND_FLOOR

from plugins.mission_control.store import MissionStore


def mission_budget_for_task(*, task_id: str, **_) -> dict | None:
    mission = MissionStore.open_default().mission_for_task(task_id)
    if mission is None or mission.budget.get("budget_usd") is None:
        return None
    return {"mission_id": mission.mission_id, "limit_usd": mission.budget["budget_usd"]}


def configured_contract(*, board: str, task_id: str, mission_budget: dict) -> bool:
    """Admit only an explicitly attested fixed-cost custom route; owner rechecks it."""
    from gateway.run import _load_gateway_config
    from nara_cli import kanban_db
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.profiles import resolve_profile_env

    try:
        with connect_closing(board=board) as conn:
            task = kanban_db.get_task(conn, task_id)
        if task is None or not task.assignee or task.goal_mode:
            # Goal-mode's auxiliary judge has a separate route and cannot yet
            # share this primary-only whole-request contract.
            return False
        home = Path(resolve_profile_env(task.assignee))
        config = _load_gateway_config(home / "config.yaml")
    except (OSError, ValueError, KeyError):
        return False
    setting = config.get("mission_control") or {}
    model = config.get("model") or {}
    provider = task.provider_override or model.get("provider")
    name = task.model_override or model.get("default")
    base_url = model.get("base_url")
    if provider != "custom" or not name or model.get("api_mode") not in (None, "chat_completions"):
        return False
    try:
        rows = _contracts(setting.get("request_cost_contracts"))
        cap = _amount(mission_budget["limit_usd"], ROUND_FLOOR)
        worker_cap = _amount(setting.get("max_worker_cost_usd", mission_budget["limit_usd"]), ROUND_FLOOR)
        endpoint = _endpoint(base_url)
    except (RequestCostBudgetError, KeyError, TypeError):
        return False
    return any(row["endpoint"] == endpoint and row["model"] == name
               and row["ceiling_microusd"] <= cap and row["ceiling_microusd"] <= worker_cap
               for row in rows)
