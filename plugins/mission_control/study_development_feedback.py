"""Bounded, value-free type diagnostics from development evaluator feedback."""

from __future__ import annotations

import json
from typing import Any


def _shape(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, dict):
        return "object"
    if isinstance(value, list):
        kinds = sorted({_shape(item) for item in value})
        return "array<" + ("|".join(kinds[:4]) if kinds else "empty") + ">"
    return "unknown"


def artifact_shape_feedback(feedback: str) -> dict[str, Any] | None:
    """Summarize JSON observed/expected type mismatches without copying values."""
    if not isinstance(feedback, str) or len(feedback) > 4000:
        return None
    try:
        payload = json.loads(feedback)
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict) or "observed" not in payload or "expected" not in payload:
        return None
    observed, expected = payload["observed"], payload["expected"]
    if isinstance(observed, dict) and isinstance(expected, dict):
        fields = sorted(set(observed) | set(expected))
        if not all(isinstance(field, str) for field in fields):
            return None
        mismatches = [{"field": field[:120],
                       "expected": _shape(expected[field]) if field in expected else "absent",
                       "observed": _shape(observed[field]) if field in observed else "absent"}
                      for field in fields[:12]
                      if ("absent" if field not in expected else _shape(expected[field])) !=
                         ("absent" if field not in observed else _shape(observed[field]))]
    else:
        mismatches = ([{"field": "$", "expected": _shape(expected), "observed": _shape(observed)}]
                      if _shape(expected) != _shape(observed) else [])
    return {"mismatches": mismatches[:6]} if mismatches else None


def build_development_feedback(previous_steps, practice, development_case_ids, minimum_score):
    """Prepare generator diagnostics strictly from the plan's development rows."""
    allowed = set(development_case_ids)
    cases = []
    for row in practice:
        if row["case_id"] not in allowed:
            raise ValueError("reserved case cannot enter development feedback")
        item = {key: row[key] for key in ("case_id", "case", "score", "feedback") if key in row}
        if row["score"] < minimum_score:
            typed = artifact_shape_feedback(row.get("feedback", ""))
            if typed is not None:
                item["artifact_shape"] = typed
        cases.append(item)
    return {"previous_steps": list(previous_steps), "cases": cases}
