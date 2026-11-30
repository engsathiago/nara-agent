"""Session-level cost status for partially priced API usage."""

from typing import Any


def fold_session_cost_status(agent: Any, status: str, source: str) -> None:
    """Keep an observed unknown cost sticky across later priced calls.

    The initial ``unknown`` state means no calls have completed yet. It is not
    evidence of missing pricing. Per-call receipts retain their own status.
    """
    if status == "unknown":
        agent._session_cost_unknown_seen = True
        agent._session_cost_unknown_source = source
    if getattr(agent, "_session_cost_unknown_seen", False) is True:
        agent.session_cost_status = "unknown"
        agent.session_cost_source = getattr(agent, "_session_cost_unknown_source", "none")
    else:
        agent.session_cost_status = status
        agent.session_cost_source = source
