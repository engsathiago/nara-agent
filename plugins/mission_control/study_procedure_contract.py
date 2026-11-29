"""Deterministic, frozen preflight for procedures with an exact JSON output contract."""

from __future__ import annotations

import re


_IDENTIFIER = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,63}\Z")
_ORDER = re.compile(r"\b(sort(?:ed|ing)?|lexicograph(?:ic|ically)?|alphabetic(?:al|ally)?|orden(?:ar|ado|ada|e))\b", re.IGNORECASE)
_SCHEMA = re.compile(r"\b(dictionary|dict|object|objeto|dicion[aá]rio|json|manifest)\b", re.IGNORECASE)


def validate_contract(value):
    if value is None:
        return None
    if not isinstance(value, dict) or set(value) != {"artifact", "output_fields", "ordered_field"}:
        raise ValueError("procedure contract requires artifact, output_fields and ordered_field")
    artifact, fields, ordered = value["artifact"], value["output_fields"], value["ordered_field"]
    if not isinstance(artifact, str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,100}\.json", artifact):
        raise ValueError("procedure artifact must be a simple JSON filename")
    if (not isinstance(fields, list) or not 2 <= len(fields) <= 10
            or any(not isinstance(item, str) or not _IDENTIFIER.fullmatch(item) for item in fields)
            or len(set(fields)) != len(fields)):
        raise ValueError("procedure output_fields must be 2-10 distinct JSON identifiers")
    if not isinstance(ordered, str) or ordered not in fields:
        raise ValueError("procedure ordered_field must name an output field")
    return {"artifact": artifact, "output_fields": list(fields), "ordered_field": ordered}


def _mentions(step, field):
    return re.search(r"(?<![A-Za-z0-9_])" + re.escape(field) + r"(?![A-Za-z0-9_])", step, re.IGNORECASE) is not None


def check_procedure(steps, contract):
    """Require a schema declaration, ordering rule and output artifact before practice.

    This is a syntax preflight, not proof that the model follows its own text.
    The development evaluator separately checks the written artifact.
    """
    spec = validate_contract(contract)
    if spec is None:
        return {"passed": True, "feedback": "No procedure preflight configured"}
    if not isinstance(steps, (tuple, list)) or any(not isinstance(step, str) for step in steps):
        raise ValueError("candidate steps must be strings")
    schema = any(_SCHEMA.search(step) and all(_mentions(step, field) for field in spec["output_fields"])
                 for step in steps)
    ordering = any(_mentions(step, spec["ordered_field"]) and _ORDER.search(step) for step in steps)
    artifact = any(spec["artifact"].casefold() in step.casefold() for step in steps)
    missing = [name for name, present in (("exact JSON output fields", schema),
                                         ("explicit ordered-field rule", ordering),
                                         ("output artifact", artifact)) if not present]
    return {"passed": not missing,
            "feedback": "Procedure preflight missing: " + ", ".join(missing) if missing else "Procedure syntax preflight passed",
            "checks": {"schema": bool(schema), "ordering": bool(ordering), "artifact": bool(artifact)}}
