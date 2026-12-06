"""Metered loopback guard for the paired trial's real Ollama calls."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Lock, Thread
import time
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


OUTPUT_CAP = 288
COMBINED_CAP = 8192


class BudgetGateway:
    def __init__(self, upstream, model, *, cloud_key=None, output_cap=OUTPUT_CAP,
                 combined_cap=COMBINED_CAP, worker_cap=None):
        self.upstream = upstream
        self.model = model
        self.cloud_key = cloud_key
        self.output_cap = output_cap
        self.combined_cap = combined_cap
        self.worker_cap = worker_cap
        self.lock = Lock()
        self.arm = None
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server.server_port}"

    def activate(self, name, team, deadline):
        slots = {"worker": 2, "leader": 1} if team else {"leader": 1}
        with self.lock:
            self.arm = {"name": name, "slots": slots, "deadline": deadline, "calls": [],
                        "output_remaining": self.output_cap, "combined_used": 0, "invalid": False}
            return self.arm

    def reserve(self, name, role, payload):
        with self.lock:
            arm = self.arm
            if arm is None or arm["name"] != name:
                return None
            slots = arm["slots"].get(role)
            call = {"role": role, "status": "rejected"}
            arm["calls"].append(call)
            if not slots or arm["invalid"] or time.monotonic() >= arm["deadline"]:
                return None
            if payload.get("model") != self.model or payload.get("stream"):
                return None
            arm["slots"][role] -= 1
            reserved_for_later = 64 * sum(arm["slots"].values())
            cap = min(arm["output_remaining"] - reserved_for_later, self.combined_cap - arm["combined_used"])
            if role == "worker" and self.worker_cap is not None:
                cap = min(cap, self.worker_cap)
            if cap <= 0:
                arm["invalid"] = True
                return None
            arm["output_remaining"] -= cap
            call.update(status="pending", output_cap=cap)
            return arm, call, cap, arm["deadline"]

    def _handler(self):
        gateway = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                return

            def respond(self, code, body):
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except (BrokenPipeError, ConnectionResetError):
                    pass  # The arm may have reached its external deadline.

            def do_POST(self):
                route = self.path.strip("/").split("/")
                if len(route) != 5 or route[2:] != ["v1", "chat", "completions"]:
                    self.respond(404, b'{"error":"unsupported endpoint"}')
                    return
                payload = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                reservation = gateway.reserve(route[0], route[1], payload)
                if not reservation:
                    self.respond(429, b'{"error":"arm request budget exhausted or invalid"}')
                    return
                arm, call, cap, deadline = reservation
                payload["max_tokens"] = cap
                payload.pop("max_completion_tokens", None)
                payload["think"] = False
                headers = {"Content-Type": "application/json"}
                if gateway.cloud_key:
                    headers["Authorization"] = "Bearer " + gateway.cloud_key
                request = Request(gateway.upstream + "/v1/chat/completions",
                                  json.dumps(payload).encode(),
                                  headers)
                started = time.monotonic()
                try:
                    opener = build_opener(ProxyHandler({}))
                    with opener.open(request, timeout=max(0.001, deadline - started)) as response:
                        data = response.read()
                    result = json.loads(data)
                    usage = result.get("usage") or {}
                except (HTTPError, URLError, TimeoutError, ValueError) as exc:
                    with gateway.lock:
                        arm["invalid"] = True
                        call.update(status=type(exc).__name__, http_status=getattr(exc, "code", None),
                                    elapsed_seconds=time.monotonic() - started)
                    self.respond(502, b'{"error":"upstream failed or deadline expired"}')
                    return
                with gateway.lock:
                    used = usage.get("completion_tokens")
                    prompt = usage.get("prompt_tokens")
                    valid = type(used) is int and 0 <= used <= cap and type(prompt) is int and prompt >= 0
                    if valid:
                        arm["output_remaining"] += cap - used
                        arm["combined_used"] += prompt + used
                    arm["invalid"] |= not valid or arm["combined_used"] > gateway.combined_cap
                    call.update(status="metered" if valid else "unverified",
                                usage=usage, elapsed_seconds=time.monotonic() - started,
                                model=result.get("model"),
                                finish_reason=(result.get("choices") or [{}])[0].get("finish_reason"))
                    valid = valid and not arm["invalid"]
                self.respond(200 if valid else 502, data if valid else
                             b'{"error":"upstream output usage could not be verified"}')

        return Handler
