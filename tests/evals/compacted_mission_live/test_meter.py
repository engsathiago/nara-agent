"""The live gate never forwards calls beyond its declared budget."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from threading import Thread
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, build_opener

from evals.compacted_mission_live import run


def test_meter_caps_calls_and_output(monkeypatch):
    observed = []

    class Upstream(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            observed.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            body = json.dumps({"usage": {"prompt_tokens": 4, "completion_tokens": 1},
                               "choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = ThreadingHTTPServer(("127.0.0.1", 0), Upstream)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    monkeypatch.setattr(run, "MAX_CALLS", 1)
    monkeypatch.setattr(run, "MAX_OUTPUT", 20)
    opener = build_opener(ProxyHandler({}))
    try:
        with run.Meter(f"http://127.0.0.1:{server.server_port}") as meter:
            request = Request(meter.endpoint + "/chat/completions",
                              json.dumps({"max_tokens": 500, "messages": [],
                                          "tools": [{"type": "function", "function": {"name": "probe"}}]}).encode(),
                              {"Content-Type": "application/json"})
            auxiliary = Request(meter.endpoint + "/chat/completions",
                                json.dumps({"messages": []}).encode(),
                                {"Content-Type": "application/json"})
            try:
                opener.open(auxiliary)
            except HTTPError as exc:
                assert exc.code == 403
            else:
                raise AssertionError("auxiliary call was forwarded")
            with opener.open(request) as response:
                assert response.status == 200
            try:
                opener.open(request)
            except HTTPError as exc:
                assert exc.code == 429
            else:
                raise AssertionError("second call was forwarded")
            assert meter.input_used == 4 and meter.denied_by_actor == {"agent": 1, "auxiliary": 1}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=3)
    assert len(observed) == 1
    assert observed[0]["max_tokens"] == 20
    assert observed[0]["model"] == run.MODEL
    assert observed[0]["stream"] is False
