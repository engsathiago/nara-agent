"""Immutable, profile-local preparation of native delegation calls.

A binding proves which instructions were prepared, not that a child executed them.
"""

from __future__ import annotations

from contextlib import closing
import hashlib
import json
import re
import sqlite3
from typing import Callable
import uuid

from plugins.plugin_storage import plugin_data_dir, plugin_db


MAX_BINDING_BYTES = 1024 * 1024


def canonical(value: object) -> str:
    encoded = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    if len(encoded.encode("utf-8")) > MAX_BINDING_BYTES:
        raise ValueError("specialist binding exceeds 1 MiB")
    return encoded


def digest(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def freeze_call(args: dict, session_id: str, tool_call_id: str, build: Callable[[], dict], *, execution_environment=None, before_build: Callable[[], None] | None = None) -> dict:
    """Serialize first preparation; replays never re-resolve a changed catalog."""
    request = args if execution_environment is None else {'args': args, 'execution_environment': execution_environment}
    request_hash = digest(canonical(request))
    identity = [session_id, tool_call_id] if session_id and tool_call_id else [uuid.uuid4().hex]
    binding_id = digest(canonical(identity))
    root = plugin_data_dir("mission-control")
    root.chmod(0o700)
    with closing(plugin_db("mission-control", "specialist-bindings.db")) as db:
        (root / "specialist-bindings.db").chmod(0o600)
        db.execute("PRAGMA busy_timeout=1000")
        db.execute("CREATE TABLE IF NOT EXISTS bindings (id TEXT PRIMARY KEY, request_hash TEXT NOT NULL, "
                   "payload TEXT NOT NULL, payload_hash TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS task_bindings (token TEXT PRIMARY KEY, binding_id TEXT NOT NULL, "
                   "task_index INTEGER NOT NULL)")
        if before_build is not None:
            existing = _existing_binding(db, binding_id, request_hash)
            if existing is not None:
                return existing
            before_build()  # Read-only discovery must not hold the profile-wide SQLite write lock.
        with db:
            db.execute("BEGIN IMMEDIATE")
            payload = _existing_binding(db, binding_id, request_hash)
            if payload is not None:
                return payload
            payload = build()
            encoded = canonical(payload)
            db.execute("INSERT INTO bindings VALUES (?, ?, ?, ?)",
                       (binding_id, request_hash, encoded, digest(encoded)))
            for index, specialist in enumerate(payload.get("specialists") or []):
                if isinstance(specialist, dict) and specialist.get("binding_token"):
                    db.execute("INSERT INTO task_bindings VALUES (?, ?, ?)",
                               (specialist["binding_token"], binding_id, index))
            return payload


def _existing_binding(db, binding_id, request_hash):
    row = db.execute("SELECT request_hash, payload, payload_hash FROM bindings WHERE id=?", (binding_id,)).fetchone()
    if row is None:
        return None
    if row[0] != request_hash:
        raise ValueError("delegation arguments changed for an existing specialist binding")
    if digest(row[1]) != row[2]:
        raise ValueError("specialist binding hash mismatch")
    payload = json.loads(row[1])
    if not isinstance(payload, dict) or not isinstance(payload.get("args"), dict):
        raise ValueError("invalid specialist binding payload")
    return payload


_BOUND_TASK_FIELDS = ("goal", "context", "task_category", "benchmark_scope", "requires_vision", "min_context",
                      "execution", "memory_ids", "role", "output_schema", "required_tools", "input_artifacts")


def _verify_selected(bound):
    selected = bound["selected"]
    if selected is None and (isinstance(bound.get("scoped_route"), dict) or bound.get("evaluation") or bound.get("ordinary_route")):
        if bound["instructions"] != "":
            raise ValueError("Unmatched scoped task has unexpected specialist instructions")
        return
    if (not isinstance(selected["source"], str) or not isinstance(selected["specialist_id"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", selected["prompt_hash"])
            or digest(bound["instructions"]) != selected["prompt_hash"]):
        raise ValueError("Specialist instructions changed")


def verified_bound_specialist(token: object, task: dict) -> dict:
    """Resolve only a frozen hook-issued token; task text and catalog metadata cannot assign policy."""
    from agent.delegation_provider import DelegationRouteError
    from tools.delegate_tool_routes import _worker_profile

    if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{48}", token):
        raise DelegationRouteError("Invalid specialist binding token")
    try:
        with closing(plugin_db("mission-control", "specialist-bindings.db")) as db:
            row = db.execute("SELECT b.payload, b.payload_hash, t.task_index FROM task_bindings t "
                             "JOIN bindings b ON b.id=t.binding_id WHERE t.token=?", (token,)).fetchone()
    except sqlite3.Error as exc:
        raise DelegationRouteError("Specialist binding is missing or unreadable") from exc
    if row is None or digest(row[0]) != row[1]:
        raise DelegationRouteError("Specialist binding is missing or corrupt")
    payload = json.loads(row[0])
    try:
        index = row[2]
        frozen_task = payload["args"]["tasks"][index]
        bound = payload["specialists"][index]
        if (index != task.get("index") or frozen_task["delegation_binding"] != token
                or bound["binding_token"] != token
                or any(frozen_task.get(key) != task.get(key) for key in _BOUND_TASK_FIELDS)):
            raise ValueError("binding fields changed")
        _verify_selected(bound)
        if "scoped_route" in bound:
            expected_mode = ('scoped_workspace' if bound['scoped_route']['scoped_execution'].get('version') == 2 else 'scoped_terminal')
            if frozen_task.get("execution") != expected_mode:
                raise ValueError("Scoped execution mode changed")
            _worker_profile(bound["scoped_route"]["worker_profile"])
        elif bound.get("operator_profile") is not None:
            _worker_profile(bound["operator_profile"])
    except (KeyError, IndexError, TypeError, ValueError) as exc:
        raise DelegationRouteError(f"Specialist binding failed verification: {exc}") from exc
    return bound


def bound_execution(token, identity):
    """Join a host-observed execution to its immutable dispatch, never its self-report."""
    if not isinstance(token, str) or not re.fullmatch(r'[0-9a-f]{48}', token):
        raise ValueError('Invalid outcome binding token')
    with closing(plugin_db('mission-control', 'specialist-bindings.db')) as db:
        row = db.execute('SELECT b.id,b.payload,b.payload_hash,t.task_index FROM task_bindings t '
                         'JOIN bindings b ON b.id=t.binding_id WHERE t.token=?', (token,)).fetchone()
    expected = digest(canonical([identity['parent_session_id'], identity['tool_call_id']]))
    if (row is None or row[0] != expected or digest(row[1]) != row[2]
            or row[3] != identity['task_index']):
        raise ValueError('Observed execution does not match its frozen binding')
    payload = json.loads(row[1])
    task = payload['args']['tasks'][row[3]]
    bound = verified_bound_specialist(token, {**task, 'index': row[3]})
    return bound, task
