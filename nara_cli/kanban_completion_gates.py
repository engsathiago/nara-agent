"""Recoverable completion refusals and durable metadata handoff requirements."""

from __future__ import annotations

import sqlite3
from typing import Optional


class HallucinatedCardsError(ValueError):
    """Claimed created cards do not exist or belong to a different worker."""

    def __init__(self, phantom: list[str], completing_task_id: str):
        self.phantom = list(phantom)
        self.completing_task_id = completing_task_id
        super().__init__(
            f"completion blocked: claimed created_cards that do not exist "
            f"or were not created by this worker: {', '.join(phantom)}"
        )


class EmptyCompletionError(ValueError):
    """Completion had no substantive result or summary evidence."""

    def __init__(self, task_id: str):
        self.task_id = task_id
        super().__init__(f"completion blocked: {task_id} has no result or summary evidence")


class CompletionRequirementError(ValueError):
    """A task's frozen completion metadata contract was not satisfied."""

    def __init__(self, task_id: str, key: str, expected: str):
        super().__init__(f"completion blocked: {task_id} requires metadata {key}={expected}")


class LiveClaimError(ValueError):
    """A live worker's run cannot be closed without its identity or an operator override."""

    def __init__(self, task_id: str):
        super().__init__(
            f"{task_id} is running under a live worker claim; pass expected_run_id "
            "(worker ownership) or force=True (explicit operator override) instead "
            "of closing the live run"
        )


def check_completion_requirement(conn: sqlite3.Connection, task_id: str, metadata: Optional[dict]) -> None:
    requirement = conn.execute(
        "SELECT metadata_key, expected_value FROM task_completion_requirements WHERE task_id = ?",
        (task_id,),
    ).fetchone()
    if requirement and (not isinstance(metadata, dict)
                        or metadata.get(requirement["metadata_key"]) != requirement["expected_value"]):
        raise CompletionRequirementError(task_id, requirement["metadata_key"], requirement["expected_value"])
