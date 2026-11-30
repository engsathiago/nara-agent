"""Supervisor-side lifecycle observation, independent of the child's model or tools."""

import logging
from pathlib import Path

logger = logging.getLogger(__name__)
_HEARTBEAT_SECONDS = 30


def observe_execution(run, parent, *, worker_id, session_id, model, provider, kind):
    from nara_cli.lifecycle import has_hook, invoke_hook
    from tools.delegate_tool_routes import delegated_profile_scope

    db_path = getattr(getattr(parent, "_session_db", None), "db_path", None)
    if not isinstance(db_path, (str, Path)) or not isinstance(worker_id, str) or not worker_id:
        return run()
    home = Path(db_path).parent
    try:
        with delegated_profile_scope(home):
            enabled = has_hook("subagent_execution")
    except Exception:
        logger.warning("Unable to inspect subagent execution observers", exc_info=True)
        enabled = False
    if not enabled:
        return run()
    metadata = dict(parent_session_id=getattr(parent, "session_id", ""), child_session_id=session_id,
                    parent_worker_id=getattr(parent, "_subagent_id", None), worker_id=worker_id,
                    model=model, provider=provider, worker_kind=kind)

    def emit(phase, status=None):
        try:
            with delegated_profile_scope(home):
                invoke_hook("subagent_execution", phase=phase, status=status, **metadata)
        except Exception:
            logger.warning("Subagent execution observer failed", exc_info=True)

    from agent.periodic_scheduler import schedule

    emit("start")
    handle = None
    status = "unknown"
    try:
        try:
            handle = schedule(lambda: emit("heartbeat"), _HEARTBEAT_SECONDS)
        except RuntimeError:
            logger.warning("Subagent heartbeat scheduler unavailable", exc_info=True)
        result = run()
        status = result.get("status", "unknown")
        if result.get("truncated") or result.get("exit_reason") == "max_iterations":
            status = "incomplete"
        elif getattr(parent, "is_interrupted", False) is True and status != "completed":
            status = "interrupted"
        return result
    finally:
        if handle is not None:
            handle.cancel(wait=5)
        emit("stop", status)
