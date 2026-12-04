"""Exact three-field oracle. Keys must occur once, and values must be integers."""

import json


def _unique_fields(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("duplicate field")
    return fields


def grade(expected: dict[str, int], response: str | None) -> dict[str, bool]:
    try:
        actual = json.loads(response or "", object_pairs_hook=_unique_fields)
    except ValueError:
        actual = None
    if not isinstance(actual, dict) or actual.keys() != expected.keys():
        return dict.fromkeys(expected, False)
    return {key: type(actual[key]) is int and actual[key] == value
            for key, value in expected.items()}
