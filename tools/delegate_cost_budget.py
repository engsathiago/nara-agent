"""Construct contracted local-store workers without changing unbudgeted delegation."""

import uuid

from agent.request_cost_budget import RequestCostBudget, cost_budget_scope


def build_budgeted_child(factory, config, **kwargs):
    limit = config.get("max_worker_cost_usd")
    if limit is None:
        return factory(**kwargs)
    session_id = kwargs.get("session_id") or uuid.uuid4().hex
    budget = RequestCostBudget(kwargs.get("session_db"), session_id, limit,
                               config.get("worker_request_cost_contracts"))
    budget.validate_client(kwargs.get("provider"), kwargs.get("base_url"),
                           kwargs.get("api_mode") or "chat_completions", kwargs.get("model"))
    kwargs.update(session_id=session_id, fallback_model=[], skip_background_review=True)
    with cost_budget_scope(budget):
        child = factory(**kwargs)
    child._request_cost_budget = budget
    return child
