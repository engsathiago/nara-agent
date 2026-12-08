"""Pre-claim admission for durable Kanban task creation namespaces."""

import logging

from nara_cli import lifecycle


_log = logging.getLogger(__name__)


def dispatch_denial(*, board: str | None, task_id: str, creation_key: str | None) -> str | None:
    if not (creation_key and creation_key.startswith("mission:")):
        return None
    # The durable namespace requires an affirmative answer even when its
    # plugin is absent, still loading, or unable to read the owning store.
    try:
        if board is None:
            from nara_cli.kanban_db import get_current_board

            board = get_current_board()
        verdicts = lifecycle.invoke_hook(
            "pre_kanban_dispatch", board=board, task_id=task_id, creation_key=creation_key,
        )
    except Exception:
        _log.debug("Kanban admission unavailable for %s", task_id, exc_info=True)
        return "mission_admission"
    if verdicts and all(verdict is True for verdict in verdicts):
        return None
    if "budget_unavailable" in verdicts:
        return "budget_unavailable"
    return "mission_admission"


def admit_claimed_run(*, board: str, task_id: str, profile: str, run_id: int,
                      claim_lock: str, creation_key: str | None,
                      context_grant: dict | None = None) -> dict | None:
    if not (creation_key and creation_key.startswith("mission:")):
        return None
    from nara_state_runtime import RuntimeStoreError

    try:
        verdicts = lifecycle.invoke_hook("kanban_run_admit", board=board, task_id=task_id,
            profile=profile, run_id=run_id, claim_lock=claim_lock, creation_key=creation_key,
            context_grant=context_grant)
    except Exception as exc:
        raise RuntimeStoreError("mission_admission") from exc
    if (len(verdicts) != 1 or not isinstance(verdicts[0], dict)
            or not isinstance(verdicts[0].get("admission_id"), str)):
        raise RuntimeStoreError("mission_admission")
    return verdicts[0]


def require_claimed_run(*, admission: dict | None, board: str, task_id: str,
                        profile: str, run_id: int, claim_lock: str,
                        creation_key: str | None) -> None:
    if not (creation_key and creation_key.startswith("mission:")):
        return
    from nara_state_runtime import RuntimeStoreError

    if not isinstance(admission, dict):
        raise RuntimeStoreError("mission_admission")
    try:
        verdicts = lifecycle.invoke_hook("kanban_run_validate", admission=admission,
            board=board, task_id=task_id, profile=profile, run_id=run_id,
            claim_lock=claim_lock, creation_key=creation_key)
    except Exception as exc:
        raise RuntimeStoreError("mission_admission") from exc
    if verdicts != [True]:
        raise RuntimeStoreError("mission_admission")


def require_current_claimed_run(*, mission_snapshot: dict, mission_id: str, board: str, task_id: str,
                                profile: str, run_id: int, claim_lock: str) -> None:
    """Fail closed when a reserved model request outlives its mission run."""
    from nara_state_runtime import RuntimeStoreError

    try:
        verdicts = lifecycle.invoke_hook("kanban_run_current", mission_snapshot=mission_snapshot,
            mission_id=mission_id,
            board=board, task_id=task_id, profile=profile, run_id=run_id,
            claim_lock=claim_lock)
    except Exception as exc:
        raise RuntimeStoreError("mission_admission") from exc
    if verdicts != [True]:
        raise RuntimeStoreError("mission_admission")
