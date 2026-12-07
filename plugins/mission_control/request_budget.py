"""Frozen Mission Control cost caps for owner-admitted Kanban workers."""

from pathlib import Path

from agent.request_cost_budget import RequestCostBudgetError, _contracts, _endpoint, _amount
from decimal import ROUND_FLOOR

from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
from plugins.mission_control.store import MissionStore


def leader_budget_for_session(*, session_id: str = "", parent_session_id: str = "", **_) -> dict | None:
    """Offer the existing mission's cost claim on every later leader turn."""
    if not session_id or parent_session_id:
        return None
    matches = [mission for mission in MissionStore.open_default().list()
               if mission.status not in TERMINAL_MISSION_STATUSES
               and mission.goal_ref.get("session_id") == session_id
               and mission.budget.get("budget_usd") is not None]
    if len(matches) != 1:
        return None
    mission = matches[0]
    return {"request_cost_budget": {"mission_id": mission.mission_id,
                                    "limit_usd": mission.budget["budget_usd"]}}


def mission_budget_for_task(*, task_id: str, board: str | None = None, **_) -> dict | None:
    from plugins.mission_control.profile_bridge import store_for_task

    store = store_for_task(task_id=task_id, board=board)
    mission = store.mission_for_task(task_id) if store is not None else None
    if mission is None or mission.budget.get("budget_usd") is None:
        return None
    return {"mission_id": mission.mission_id, "limit_usd": mission.budget["budget_usd"]}


def goal_judge_contract(config: dict, rows: list[dict], cap: int, worker_cap: int) -> bool:
    """Goal-mode's judge needs its own explicit whole-request ceiling."""
    auxiliary = config.get("auxiliary") or {}
    judge = auxiliary.get("goal_judge") if isinstance(auxiliary, dict) else None
    if (not isinstance(judge, dict) or judge.get("provider") != "custom"
            or not isinstance(judge.get("model"), str) or not judge["model"]
            or judge.get("api_mode") not in (None, "chat_completions")):
        return False
    try:
        endpoint = _endpoint(judge.get("base_url"))
    except RequestCostBudgetError:
        return False
    return any(row["endpoint"] == endpoint and row["model"] == judge["model"]
               and row["ceiling_microusd"] <= cap and row["ceiling_microusd"] <= worker_cap
               for row in rows)


def configured_contract(*, board: str, task_id: str, mission_budget: dict) -> bool:
    """Admit only an explicitly attested fixed-cost custom route; owner rechecks it."""
    from gateway.run import _load_gateway_config
    from nara_cli import kanban_db
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.profiles import resolve_profile_env

    try:
        with connect_closing(board=board) as conn:
            task = kanban_db.get_task(conn, task_id)
        if task is None or not task.assignee:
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
    primary = any(row["endpoint"] == endpoint and row["model"] == name
                  and row["ceiling_microusd"] <= cap and row["ceiling_microusd"] <= worker_cap
                  for row in rows)
    return primary and (not task.goal_mode or goal_judge_contract(config, rows, cap, worker_cap))
