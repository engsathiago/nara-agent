"""Trusted context for a goal judge called before a Kanban handoff commits."""


def handoff_evidence(action: str, summary: str) -> str:
    """Avoid a circular demand that a pending handoff must already be complete."""
    return (
        f"Kanban runtime context: the worker invoked {action} now. The board will commit "
        "this handoff only if the judge accepts it. If the goal asks for this handoff, "
        "evaluate the substantive deliverable and the worker's evidence; do not require "
        "the handoff to have committed before this pre-commit judgment. The invocation "
        "itself is not evidence that the deliverable exists.\n\n"
        f"Worker's handoff summary:\n{summary}"
    )
