"""Pre-claim admission for durable Kanban task creation namespaces."""

import logging

from nara_cli import lifecycle


_log = logging.getLogger(__name__)


def dispatch_admitted(*, board: str | None, task_id: str, creation_key: str | None) -> bool:
    if not (creation_key and creation_key.startswith("mission:")):
        return True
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
        return False
    return bool(verdicts) and all(verdict is True for verdict in verdicts)
