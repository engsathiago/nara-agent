"""Privacy-conscious local Experience Ledger for mission execution facts."""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from nara_cli.sqlite_util import open_db, transaction
from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES, utc_now
from plugins.mission_control.store import MissionStore
from plugins.plugin_storage import plugin_data_dir


DB_SCHEMA_VERSION = 1
OFFICE_ACTIVITY_LIMIT = 24
OFFICE_FAILURE_LIMIT = 8
_SAFE_TOOL_NAME = re.compile(r"[A-Za-z0-9_.:-]{1,64}\Z")


def default_ledger_path() -> Path:
    return plugin_data_dir("mission-control") / "experience-ledger.db"


def _initialize(conn: sqlite3.Connection) -> None:
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS experience_events (
            event_id TEXT PRIMARY KEY,
            mission_id TEXT,
            task_id TEXT,
            session_id TEXT,
            turn_id TEXT,
            agent_id TEXT,
            kind TEXT NOT NULL,
            status TEXT,
            tool TEXT,
            model TEXT,
            provider TEXT,
            duration_ms INTEGER,
            input_tokens INTEGER,
            output_tokens INTEGER,
            cost_usd REAL,
            payload_json TEXT NOT NULL,
            occurred_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
        );
        CREATE INDEX IF NOT EXISTS experience_mission_time
            ON experience_events (mission_id, occurred_at, event_id);
        CREATE INDEX IF NOT EXISTS experience_session_time
            ON experience_events (session_id, occurred_at, event_id);
    """)
    current = int(conn.execute("PRAGMA user_version").fetchone()[0])
    if current not in {0, DB_SCHEMA_VERSION}:
        raise RuntimeError(f"unsupported Experience Ledger schema {current}")
    conn.execute(f"PRAGMA user_version={DB_SCHEMA_VERSION}")
    conn.commit()


def _safe_int(value: Any) -> int | None:
    try:
        return int(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _safe_float(value: Any) -> float | None:
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


class ExperienceLedger:
    def __init__(self, path: Path | str):
        self.path = Path(path)

    @classmethod
    def open_default(cls) -> ExperienceLedger:
        return cls(default_ledger_path())

    def _connect(self) -> sqlite3.Connection:
        return open_db(
            self.path,
            db_label="plugin-data/mission-control/experience-ledger.db",
            synchronous_full=True,
            initialize=_initialize,
        )

    def record(
        self,
        *,
        kind: str,
        event_id: str | None = None,
        mission_id: str | None = None,
        task_id: str | None = None,
        session_id: str | None = None,
        turn_id: str | None = None,
        agent_id: str | None = None,
        status: str | None = None,
        tool: str | None = None,
        model: str | None = None,
        provider: str | None = None,
        duration_ms: int | None = None,
        input_tokens: int | None = None,
        output_tokens: int | None = None,
        cost_usd: float | None = None,
        payload: dict[str, Any] | None = None,
    ) -> str:
        identity = event_id or uuid.uuid4().hex
        encoded = json.dumps(payload or {}, sort_keys=True, ensure_ascii=False, default=str)
        with transaction(self._connect(), immediate=True) as conn:
            conn.execute(
                """INSERT OR IGNORE INTO experience_events (
                    event_id, mission_id, task_id, session_id, turn_id, agent_id, kind, status,
                    tool, model, provider, duration_ms, input_tokens, output_tokens, cost_usd,
                    payload_json, occurred_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    identity, mission_id, task_id, session_id, turn_id, agent_id, kind, status,
                    tool, model, provider, duration_ms, input_tokens, output_tokens, cost_usd, encoded,
                    utc_now(),
                ),
            )
        return identity

    def events(self, mission_id: str) -> list[dict[str, Any]]:
        with transaction(self._connect()) as conn:
            rows = conn.execute(
                "SELECT * FROM experience_events WHERE mission_id = ? ORDER BY occurred_at, event_id",
                (mission_id,),
            ).fetchall()
        return [{**dict(row), "payload": json.loads(row["payload_json"])} for row in rows]

    def retention_status(self) -> dict[str, Any]:
        """Report durable originals and storage pressure without expiring evidence."""
        result: dict[str, Any] = {
            "state": "not_created",
            "policy": "preserve_originals",
            "automatic_expiry_days": None,
            "office_activity_limit": OFFICE_ACTIVITY_LIMIT,
            "schema_version": DB_SCHEMA_VERSION,
            "event_count": 0,
            "oldest_event_at": None,
            "newest_event_at": None,
            "database_bytes": 0,
        }
        if not self.path.exists():
            return result
        with transaction(self._connect()) as conn:
            result["state"] = "available"
            row = conn.execute(
                "SELECT COUNT(*) AS count, MIN(occurred_at) AS oldest, "
                "MAX(occurred_at) AS newest FROM experience_events"
            ).fetchone()
            result["event_count"] = row["count"]
            result["oldest_event_at"] = row["oldest"]
            result["newest_event_at"] = row["newest"]
            result["database_bytes"] = (
                conn.execute("PRAGMA page_count").fetchone()[0]
                * conn.execute("PRAGMA page_size").fetchone()[0]
            )
        return result

    def recent_tool_activity(self, mission_ids: list[str], *, limit: int = OFFICE_ACTIVITY_LIMIT,
                             include_session: bool = False) -> list[dict[str, Any]]:
        """Bounded Office projection; session identity is opt-in for the server-side join."""
        if not mission_ids:
            return []
        count = max(1, min(int(limit), OFFICE_ACTIVITY_LIMIT))
        unique_ids = list(dict.fromkeys(mission_ids))
        candidates: list[tuple[str, str, dict[str, Any]]] = []
        with transaction(self._connect()) as conn:
            # Chunk IDs for SQLite's variable limit. Each chunk supplies at most `count` candidates.
            for start in range(0, len(unique_ids), 400):
                ids = unique_ids[start:start + 400]
                placeholders = ",".join("?" for _ in ids)
                rows = conn.execute(
                    f"""SELECT event_id, mission_id, task_id, session_id, kind, status, tool, duration_ms, occurred_at
                        FROM experience_events
                        WHERE mission_id IN ({placeholders}) AND kind IN ('tool.started', 'tool.completed')
                        ORDER BY occurred_at DESC, event_id DESC LIMIT ?""",
                    (*ids, count),
                ).fetchall()
                for row in rows:
                    event = dict(row)
                    tool = event["tool"]
                    projected = {
                        "event_id": hashlib.sha256(event["event_id"].encode()).hexdigest()[:16],
                        "mission_id": event["mission_id"],
                        "task_id": event["task_id"],
                        "kind": event["kind"],
                        "status": event["status"] if event["status"] in {"pending", "ok", "failed", "unknown", "cancelled"} else "unknown",
                        "tool": tool if isinstance(tool, str) and _SAFE_TOOL_NAME.fullmatch(tool) else "tool",
                        "duration_ms": event["duration_ms"] if isinstance(event["duration_ms"], int) and event["duration_ms"] >= 0 else None,
                        "occurred_at": event["occurred_at"],
                    }
                    if include_session:
                        projected["session_id"] = event["session_id"]
                    candidates.append((event["occurred_at"], event["event_id"], projected))
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in candidates[:count]]

    def office_tool_failures(self, mission_ids: list[str]) -> dict[str, Any]:
        """Count recorded failed tool completions; return bounded, safe details."""
        if not mission_ids:
            return {"count": 0, "recent": []}
        unique_ids = list(dict.fromkeys(mission_ids))
        total = 0
        candidates: list[tuple[str, str, dict[str, Any]]] = []
        with transaction(self._connect()) as conn:
            for start in range(0, len(unique_ids), 400):
                ids = unique_ids[start:start + 400]
                placeholders = ",".join("?" for _ in ids)
                scope = f"mission_id IN ({placeholders}) AND kind = 'tool.completed' AND status = 'failed'"
                total += conn.execute(
                    f"SELECT COUNT(*) FROM experience_events WHERE {scope}", ids,
                ).fetchone()[0]
                rows = conn.execute(
                    f"""SELECT event_id, mission_id, task_id, tool, occurred_at
                        FROM experience_events WHERE {scope}
                        ORDER BY occurred_at DESC, event_id DESC LIMIT ?""",
                    (*ids, OFFICE_FAILURE_LIMIT),
                ).fetchall()
                for row in rows:
                    tool = row["tool"]
                    candidates.append((row["occurred_at"], row["event_id"], {
                        "event_id": hashlib.sha256(row["event_id"].encode()).hexdigest()[:16],
                        "mission_id": row["mission_id"], "task_id": row["task_id"],
                        "tool": tool if isinstance(tool, str) and _SAFE_TOOL_NAME.fullmatch(tool) else "tool",
                        "occurred_at": row["occurred_at"],
                    }))
        candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return {"count": total, "recent": [item[2] for item in candidates[:OFFICE_FAILURE_LIMIT]]}

    def office_task_evidence(self, mission_id: str, task_id: str, *, session_id: str | None = None) -> dict[str, Any]:
        """Bounded task traces, optionally narrowed to a proven worker session."""
        session_clause = " AND session_id = ?" if session_id is not None else ""
        args = (mission_id, task_id, session_id) if session_id is not None else (mission_id, task_id)
        with transaction(self._connect()) as conn:
            rows = conn.execute(
                f"""SELECT event_id, kind, status, tool, turn_id, payload_json, duration_ms, occurred_at
                   FROM experience_events
                   WHERE mission_id = ? AND task_id = ?
                     {session_clause} AND kind IN ('tool.started', 'tool.completed')
                   ORDER BY occurred_at DESC, event_id DESC LIMIT ?""",
                (*args, OFFICE_ACTIVITY_LIMIT),
            ).fetchall()
            totals = conn.execute(
                f"""SELECT COUNT(*) AS calls, COUNT(input_tokens) AS input_known,
                          SUM(input_tokens) AS input_tokens,
                          COUNT(output_tokens) AS output_known,
                          SUM(output_tokens) AS output_tokens,
                          COUNT(CASE WHEN cost_usd >= 0 AND cost_usd < 1e100 THEN 1 END) AS cost_known,
                          SUM(CASE WHEN cost_usd >= 0 AND cost_usd < 1e100 THEN cost_usd END) AS cost_known_usd
                   FROM experience_events
                   WHERE mission_id = ? AND task_id = ? {session_clause} AND kind = 'llm.completed'""",
                args,
            ).fetchone()
            retries = conn.execute(
                f"""SELECT COUNT(*) FROM experience_events
                    WHERE mission_id = ? AND task_id = ? {session_clause}
                      AND kind = 'llm.retry.started'""",
                args,
            ).fetchone()[0]
            failures = conn.execute(
                f"""SELECT COUNT(*) FROM experience_events
                    WHERE mission_id = ? AND task_id = ? {session_clause}
                      AND kind = 'llm.request.failed'""",
                args,
            ).fetchone()[0]
        activity = []
        for row in rows:
            tool = row["tool"]
            payload = json.loads(row["payload_json"])
            artifact_ids = payload.get("artifact_ids")
            activity.append({
                "event_id": hashlib.sha256(row["event_id"].encode()).hexdigest()[:16],
                "turn_id": hashlib.sha256(row["turn_id"].encode()).hexdigest()[:16] if row["turn_id"] else None,
                "artifact_ids": [hashlib.sha256(item.encode()).hexdigest()[:16] for item in artifact_ids
                                 if isinstance(item, str)] if isinstance(artifact_ids, list) else [],
                "kind": row["kind"],
                "status": row["status"] if row["status"] in {"pending", "ok", "failed", "unknown", "cancelled"} else "unknown",
                "tool": tool if isinstance(tool, str) and _SAFE_TOOL_NAME.fullmatch(tool) else "tool",
                "duration_ms": row["duration_ms"] if isinstance(row["duration_ms"], int) and row["duration_ms"] >= 0 else None,
                "occurred_at": row["occurred_at"],
            })
        calls = totals["calls"]
        known_cost = totals["cost_known_usd"]
        if known_cost is not None and not math.isfinite(known_cost):
            known_cost = None
        unknown_cost_calls = calls - totals["cost_known"]
        if calls and known_cost is None:
            unknown_cost_calls = max(1, unknown_cost_calls)
        return {"activity": activity, "api_retry_attempts": retries, "api_failed_attempts": failures, "usage": {
            "llm_calls": calls,
            "input_tokens": totals["input_tokens"] if calls and totals["input_known"] == calls else None,
            "output_tokens": totals["output_tokens"] if calls and totals["output_known"] == calls else None,
            "cost_usd": known_cost if calls and unknown_cost_calls == 0 else None,
            "cost_known_usd": known_cost,
            "unknown_cost_calls": unknown_cost_calls,
        }}

    def mission_tree(self, missions: MissionStore, mission_id: str) -> dict[str, Any]:
        mission = missions.get(mission_id)
        if mission is None:
            return {"mission_id": mission_id, "error": "mission not found"}
        experiences = self.events(mission_id)
        known_cost = sum(
            item["cost_usd"] for item in experiences
            if isinstance(item["cost_usd"], (int, float))
            and math.isfinite(item["cost_usd"]) and item["cost_usd"] >= 0
        )
        unknown_cost_calls = sum(
            item["kind"] == "llm.completed"
            and not (isinstance(item["cost_usd"], (int, float))
                     and math.isfinite(item["cost_usd"]) and item["cost_usd"] >= 0)
            for item in experiences
        )
        tasks = []
        for task_id, status in mission.task_states.items():
            task_events = [item for item in experiences if item["task_id"] == task_id]
            tasks.append({
                "task_id": task_id,
                "status": status,
                "agents": sorted({item["agent_id"] for item in task_events if item["agent_id"]}),
                "turns": sorted({item["turn_id"] for item in task_events if item["turn_id"]}),
                "tools": [item for item in task_events if item["kind"].startswith("tool.")],
            })
        return {
            "mission": mission.to_dict(),
            "mission_events": [event.to_dict() for event in missions.events(mission_id)],
            "tasks": tasks,
            "artifacts": list(mission.artifacts.values()),
            "verifications": list(mission.verifications.values()),
            "experience_events": experiences,
            "totals": {
                "duration_ms": sum(item["duration_ms"] or 0 for item in experiences),
                "input_tokens": sum(item["input_tokens"] or 0 for item in experiences),
                "output_tokens": sum(item["output_tokens"] or 0 for item in experiences),
                "cost_usd": known_cost if unknown_cost_calls == 0 else None,
                "cost_known_usd": known_cost,
                "unknown_cost_calls": unknown_cost_calls,
                "errors": sum(item["status"] in {"error", "failed"} for item in experiences),
            },
        }


def mission_for_session(store: MissionStore, session_id: str):
    latest_terminal = None
    for mission in store.list():
        if str(mission.goal_ref.get("session_id") or "") != session_id:
            continue
        if mission.status not in TERMINAL_MISSION_STATUSES:
            return mission
        if latest_terminal is None:
            latest_terminal = mission
    return latest_terminal


def record_llm_call(
    session_id: str = "",
    task_id: str = "",
    turn_id: str = "",
    api_request_id: str = "",
    model: str = "",
    provider: str = "",
    api_duration: float | None = None,
    usage: dict[str, Any] | None = None,
    cost_usd: float | None = None,
    status: str = "ok",
    **_: Any,
) -> None:
    """Record one observed primary response per runtime request identity."""
    if not session_id or not api_request_id:
        return
    missions = MissionStore.open_default()
    mission = missions.mission_for_task(task_id) if task_id else mission_for_session(missions, session_id)
    if mission is None:
        return
    token_usage = usage or {}
    signature = hashlib.sha256(
        f"{mission.mission_id}\0{session_id}\0{api_request_id}".encode()).hexdigest()
    ExperienceLedger.open_default().record(
        event_id=f"llm:request:{signature}",
        kind="llm.completed",
        mission_id=mission.mission_id,
        task_id=task_id or None,
        session_id=session_id,
        turn_id=turn_id or None,
        agent_id=session_id,
        model=model or None,
        provider=provider or None,
        duration_ms=round(api_duration * 1000) if api_duration is not None else None,
        input_tokens=_safe_int(token_usage.get("prompt_tokens", token_usage.get("input_tokens"))),
        output_tokens=_safe_int(token_usage.get("output_tokens", token_usage.get("completion_tokens"))),
        cost_usd=_safe_float(cost_usd),
        status=status,
        payload={"source": "post_api_request", "usage_keys": sorted(token_usage)},
    )


def record_model_fallback(
    session_id: str = "", task_id: str = "", turn_id: str = "", api_request_id: str = "",
    from_model: str = "", from_provider: str = "", to_model: str = "", to_provider: str = "",
    reason: str = "unknown", **_: Any,
) -> None:
    """Attach a real runtime route change to its owning mission without raw error text."""
    if not session_id or not to_model or not to_provider:
        return
    missions = MissionStore.open_default()
    mission = missions.mission_for_task(task_id) if task_id else mission_for_session(missions, session_id)
    if mission is None:
        return
    signature = hashlib.sha256(
        f"{mission.mission_id}\0{session_id}\0{turn_id}\0{api_request_id}\0"
        f"{from_provider}\0{from_model}\0{to_provider}\0{to_model}".encode()
    ).hexdigest()
    ExperienceLedger.open_default().record(
        event_id=f"llm-fallback:{signature}", kind="llm.route.changed",
        mission_id=mission.mission_id, task_id=task_id or None,
        session_id=session_id, turn_id=turn_id or None, agent_id=session_id,
        model=to_model, provider=to_provider, status="active",
        payload={"from_model": from_model, "from_provider": from_provider,
                 "to_model": to_model, "to_provider": to_provider,
                 "reason": reason, "failed_api_request_id": api_request_id or None},
    )


def record_api_retry(
    session_id: str = "", task_id: str = "", turn_id: str = "", api_request_id: str = "",
    retry_count: int = 0, model: str = "", provider: str = "", **_: Any,
) -> None:
    """Persist only API requests the runtime entered with a positive retry counter.

    This does not claim that an earlier failure was retryable or that the transport
    completed the new attempt. Recovery paths that reuse counter zero are excluded.
    """
    if not session_id or not api_request_id or not isinstance(retry_count, int) or retry_count <= 0:
        return
    missions = MissionStore.open_default()
    mission = missions.mission_for_task(task_id) if task_id else mission_for_session(missions, session_id)
    if mission is None:
        return
    identity = hashlib.sha256(
        f"{mission.mission_id}\0{session_id}\0{api_request_id}\0{retry_count}".encode()
    ).hexdigest()
    ExperienceLedger.open_default().record(
        event_id=f"llm-retry:{identity}", kind="llm.retry.started",
        mission_id=mission.mission_id, task_id=task_id or None,
        session_id=session_id, turn_id=turn_id or None, agent_id=session_id,
        model=model or None, provider=provider or None, status="started",
        payload={"attempt_number": retry_count + 1},
    )


def record_api_failure(
    session_id: str = "", task_id: str = "", turn_id: str = "", api_request_id: str = "",
    retry_count: int | None = None, api_call_count: int | None = None,
    model: str = "", provider: str = "", api_duration: float | None = None,
    status_code: int | None = None, retryable: bool | None = None, **_: Any,
) -> None:
    """Record a failed runtime attempt without claiming delivery, usage, or billing."""
    if not session_id or not api_request_id:
        return
    missions = MissionStore.open_default()
    mission = missions.mission_for_task(task_id) if task_id else mission_for_session(missions, session_id)
    if mission is None:
        return
    attempt = retry_count if type(retry_count) is int and retry_count >= 0 else api_call_count
    identity = hashlib.sha256(
        f"{mission.mission_id}\0{session_id}\0{api_request_id}\0{attempt}".encode()
    ).hexdigest()
    ExperienceLedger.open_default().record(
        event_id=f"llm-failed:{identity}", kind="llm.request.failed",
        mission_id=mission.mission_id, task_id=task_id or None,
        session_id=session_id, turn_id=turn_id or None, agent_id=session_id,
        model=model or None, provider=provider or None,
        duration_ms=round(api_duration * 1000) if type(api_duration) in (int, float)
        and math.isfinite(api_duration) and api_duration >= 0 else None,
        status="failed",
        payload={"attempt_number": attempt + 1 if type(attempt) is int and attempt >= 0 else None,
                 "status_code": status_code if type(status_code) is int and 100 <= status_code <= 599 else None,
                 "retryable": retryable if type(retryable) is bool else None,
                 "delivery": "unknown", "usage": "unknown", "billing": "unknown"},
    )
