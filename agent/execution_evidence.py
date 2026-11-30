"""Bounded, per-child observations from Nara's actual API request seams."""

import hashlib
import json
import time
from urllib.parse import urlsplit, urlunsplit


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                                     allow_nan=False).encode()).hexdigest()


def text_digest(value):
    return hashlib.sha256((value or "").encode()).hexdigest()


def endpoint_digest(endpoint):
    parsed = urlsplit(endpoint or "")
    host = parsed.hostname or ""
    if ":" in host:
        host = f"[{host}]"
    authority = f"{host}:{parsed.port}" if parsed.port else host
    return text_digest(urlunsplit((parsed.scheme, authority, parsed.path, "", "")))


def tool_surface(tools):
    if not isinstance(tools, list):
        return {"tools": [], "tools_schema_sha256": None}
    names = sorted({str((tool.get("function") or tool).get("name")) for tool in tools if isinstance(tool, dict)
                    and (tool.get("function") or tool).get("name")})
    return {"tools": names, "tools_schema_sha256": digest(tools)}


class ExecutionEvidence:
    """One collector per child; no messages, credentials or raw outputs are retained.

    Attempts are Nara request attempts, not SDK-internal HTTP retries. Server model
    identifiers are reported evidence, not independent identity attestation.
    """

    def __init__(self):
        self.attempts = []
        self.truncated = False
        self.unsupported_route = False

    def start(self, agent, request_id, request):
        if len(self.attempts) >= 64:
            self.truncated = True
            return
        request = request or {}
        self.unsupported_route |= agent.provider == "moa"
        self.attempts.append({"request_id": request_id, "model": request.get("model") or agent.model,
            "provider": agent.provider, "endpoint_sha256": endpoint_digest(agent.base_url),
            "status": "pending", "response_model": None, "served_model": None, "usage": None,
            "duration_ms": None, **tool_surface(request.get("tools", [])),
            "prompt_sha256": digest({key: request.get(key) for key in ("messages", "input", "system", "instructions")}),
            "_started": time.monotonic()})

    def finish(self, agent, request_id, *, response=None, error=False):
        row = next((item for item in reversed(self.attempts) if item["request_id"] == request_id), None)
        if row is None:
            self.truncated = True
            return
        row.update(status="error" if error else "response", duration_ms=max(0, int((time.monotonic() - row["_started"]) * 1000)))
        if response is not None:
            row.update(response_model=getattr(response, "model", None),
                       served_model=getattr(agent, "last_served_model", None),
                       usage=agent._usage_summary_for_api_request_hook(response))

    def snapshot(self):
        attempts = [{key: value for key, value in row.items() if key != "_started"} for row in self.attempts]
        return {"attempts": attempts, "truncated": self.truncated, "scope": "main_turn_requests",
                "provenance": "observed_attempts" if attempts and not self.truncated and not self.unsupported_route
                and all(row["status"] != "pending" for row in attempts)
                and any(row["status"] == "response" and row.get("response_model") for row in attempts) else "unknown"}


def request_started(agent, request_id, request):
    collector = getattr(agent, "_execution_evidence", None)
    if isinstance(collector, ExecutionEvidence):
        try:
            collector.start(agent, request_id, request)
        except (TypeError, ValueError, AttributeError, RecursionError):
            collector.truncated = True  # observation failure must not change execution


def request_finished(agent, request_id, *, response=None, error=False):
    collector = getattr(agent, "_execution_evidence", None)
    if isinstance(collector, ExecutionEvidence):
        try:
            collector.finish(agent, request_id, response=response, error=error)
        except (TypeError, ValueError, AttributeError, RecursionError):
            collector.truncated = True
