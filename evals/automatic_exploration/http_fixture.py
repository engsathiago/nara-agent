"""Controlled local model protocol, including explicitly simulated Ollama metadata."""

from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json


@contextmanager
def model_server(reply, models, unavailable_models=()):
    from agent.memory_provider import spawn_context_thread
    records = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def emit(self, payload, status=200, content_type="application/json"):
            encoded = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(encoded)))
            self.end_headers()
            self.wfile.write(encoded)

        def do_GET(self):
            if self.path == "/api/tags":
                self.emit({"models": [{"name": model, "model": model, "digest": "controlled"} for model in models]})
            elif self.path in {"/v1/models", "/api/v1/models"}:
                self.emit({"data": [{"id": model, "object": "model"} for model in models]})
            else:
                self.emit({"error": "not a fixture route"}, 404)

        def do_POST(self):
            size = int(self.headers.get("Content-Length", "0"))
            if size > 1048576:
                self.emit({"error": "request too large"}, 413)
                return
            body = json.loads(self.rfile.read(size))
            record = {"path": self.path, "request": body}
            records.append(record)
            if self.path == "/api/show" and body.get("model") in unavailable_models:
                record.update(status=404, metadata_simulated=True, error="declared unavailable model")
                self.emit({"error": "declared unavailable model"}, 404)
                return
            if self.path == "/api/show":
                payload = {"model_info": {"general.architecture": "controlled",
                           "controlled.context_length": 65536}, "capabilities": ["completion", "tools"]}
                record.update(status=200, response=payload, metadata_simulated=True)
                self.emit(payload)
                return
            if not isinstance(body.get("messages"), list):
                record.update(status=404)
                self.emit({"error": "chat required"}, 404)
                return
            try:
                message = reply(body)
            except ValueError as exc:
                record.update(status=400, error=str(exc))
                self.emit({"error": {"message": str(exc), "type": "invalid_request_error"}}, 400)
                return
            record.update(status=200, response=message)
            model = body["model"]
            finish = "tool_calls" if message.get("tool_calls") else "stop"
            usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}
            if body.get("stream"):
                delta = {"role": "assistant", "content": message.get("content") or ""}
                if message.get("tool_calls"):
                    delta["tool_calls"] = [{"index": i, **call} for i, call in enumerate(message["tool_calls"])]
                frames = [{"id": "controlled", "object": "chat.completion.chunk", "model": model,
                           "choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                          {"id": "controlled", "object": "chat.completion.chunk", "model": model,
                           "choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage}]
                payload = b"".join(f"data: {json.dumps(frame)}\n\n".encode() for frame in frames) + b"data: [DONE]\n\n"
                self.emit(payload, content_type="text/event-stream")
            else:
                self.emit({"id": "controlled", "object": "chat.completion", "model": model,
                           "choices": [{"index": 0, "message": message, "finish_reason": finish}], "usage": usage})

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = spawn_context_thread(server.serve_forever, name="automatic-exploration-http")
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_address[1]}/v1", records
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()
