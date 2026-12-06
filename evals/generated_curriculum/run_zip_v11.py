"""One opt-in Cloud-taught, local-executor ZIP v11 transfer experiment."""

from __future__ import annotations

import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread
import time
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from evals.generated_curriculum import run_zip_v9 as base


PANEL = Path(__file__).with_name("zip_metadata_v11_preregistered.json")
PANEL_HASH = "1ac954442adb3b7d92770b9360d59362945362acf10516405432c1df1299e410"
ARCHIVE_HASHES = {
    "practice": "76f1bb76099c945553850ef228daca1d556f07c12aeaadeda91cfca29fbdbf94",
    "transfer": "b97ed439426f743ec1b4a87017be0a9137986d60ef20b344d431565099372653",
    "canary": "88d2e6c5b17fa34ec29300cc2eca545db89fce4a38a80a096c179299e9aef049",
}
TEACHER = "gpt-oss:120b-cloud"
REPORTED_MODELS = frozenset({TEACHER, "gpt-oss:120b"})
MAX_CALLS = 2
MAX_OUTPUT = 1024
STOP_INPUT = 15000
MAX_INPUT = 22000
DEADLINE = 90

base.PANEL = PANEL
base.PANEL_HASH = PANEL_HASH
base.ARCHIVE_HASHES = ARCHIVE_HASHES
base.REMAINING_SECONDS = 510
base.OBJECTIVE = (
    "Study how to inspect individual ZIP member records without extraction. Write a JSON manifest "
    "with exactly files (sorted literal regular-member names, retaining duplicate names), "
    "total_file_bytes (sum of uncompressed bytes from each ZipInfo record, even if names repeat), "
    "and directory_count. Do not use getinfo(name) to calculate duplicate-member sizes."
)


class Meter:
    """Count Cloud teaching calls and refuse unmeasured or excess traffic."""

    def __init__(self):
        self.started = time.monotonic()
        self.lock = Lock()
        self.calls: list[dict] = []
        self.denied = 0
        self.input_used = 0
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self.handler())
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    @property
    def endpoint(self):
        return f"http://127.0.0.1:{self.server.server_port}/v1"

    def __enter__(self):
        self.thread.start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def handler(self):
        meter = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def send_json(self, status, body):
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    return self.send_json(404, b"{}")
                size = int(self.headers.get("Content-Length", "0"))
                if size < 1 or size > 250000:
                    return self.send_json(413, b'{"error":"request too large"}')
                try:
                    payload = json.loads(self.rfile.read(size))
                except ValueError:
                    return self.send_json(400, b'{"error":"invalid request"}')
                if payload.get("model") != TEACHER:
                    with meter.lock:
                        meter.denied += 1
                    return self.send_json(422, b'{"error":"unexpected wire model"}')
                with meter.lock:
                    if (len(meter.calls) >= MAX_CALLS or meter.input_used >= STOP_INPUT
                            or time.monotonic() - meter.started >= DEADLINE):
                        meter.denied += 1
                        return self.send_json(429, b'{"error":"teaching budget reached"}')
                    row = {"status": "sent", "wire_model": payload["model"]}
                    meter.calls.append(row)
                payload.update(stream=False, think=False, max_tokens=MAX_OUTPUT)
                payload.pop("max_completion_tokens", None)
                request = Request("http://127.0.0.1:11434/v1/chat/completions",
                                  json.dumps(payload).encode(), {"Content-Type": "application/json"})
                try:
                    with build_opener(ProxyHandler({})).open(request,
                            timeout=max(1, DEADLINE - (time.monotonic() - meter.started))) as response:
                        body = response.read()
                    result = json.loads(body)
                    usage = result.get("usage") or {}
                    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    finish = (result.get("choices") or [{}])[0].get("finish_reason")
                    reported_model = result.get("model")
                    valid = (type(prompt) is int and type(completion) is int
                             and 0 <= completion <= MAX_OUTPUT and finish == "stop"
                             and isinstance(reported_model, str)
                             and reported_model in REPORTED_MODELS)
                    with meter.lock:
                        row.update(status="metered" if valid else "unverified",
                                   input=prompt, output=completion, finish_reason=finish,
                                   reported_model=reported_model)
                        if valid:
                            meter.input_used += prompt
                    self.send_json(200 if valid else 502,
                                   body if valid else b'{"error":"unverified generation usage"}')
                except Exception as exc:
                    with meter.lock:
                        row.update(status=type(exc).__name__)
                    self.send_json(502, b'{"error":"teaching backend unavailable"}')

        return Handler


def _cloud_stub_available():
    with urlopen("http://127.0.0.1:11434/api/tags", timeout=5) as response:
        models = json.load(response)["models"]
    return any(row["name"] == TEACHER for row in models)


def _verify_teacher_receipt(study: dict, calls: list[dict]) -> None:
    reported = study.get("model")
    route = study.get("model_route") or {}
    if (study.get("status") != "candidate" or reported not in REPORTED_MODELS
            or route != {"requested_model": TEACHER, "wire_model": TEACHER,
                         "reported_model": reported}
            or not calls
            or any(row.get("wire_model") != TEACHER or row.get("reported_model") != reported
                   for row in calls)):
        raise ValueError("Cloud teacher route identity does not match preregistration")


def generate(root: Path, frozen_digest: str):
    started = time.monotonic()
    frozen = base._verify(root, frozen_digest)
    if not _cloud_stub_available():
        raise ValueError("Cloud teacher is not available through local Ollama")
    home = root / "profile"
    config_path = home / "config.yaml"
    original_config = config_path.read_bytes()
    config = json.loads(original_config)
    env = {key: value for key, value in os.environ.items() if key in {"PATH", "LANG", "TZ", "PYTHONPATH"}}
    env["NARA_HOME"] = str(home)
    subprocess.run([sys.executable, "-c", "import nara_yaml, nara_cli.main"],
                   env=env, capture_output=True, timeout=10, check=True)
    (root / "generation.started").touch(exist_ok=False)
    with Meter() as meter:
        child = None
        timeout_error = None
        config["model"] = {"provider": "custom", "default": TEACHER,
                           "base_url": meter.endpoint, "api_key": "local-eval", "streaming": False}
        config_path.write_text(json.dumps(config, ensure_ascii=False), encoding="utf-8")
        try:
            with (root / "generation.stdout").open("wb") as stdout, (root / "generation.stderr").open("wb") as stderr:
                try:
                    child = subprocess.run([sys.executable, "-m", "nara_cli.main", "mission", "learn-media-study",
                                            frozen["source_id"], "--objective", base.OBJECTIVE],
                                           env=env, stdout=stdout, stderr=stderr, timeout=DEADLINE, check=False)
                except subprocess.TimeoutExpired as exc:
                    timeout_error = type(exc).__name__
        finally:
            config_path.write_bytes(original_config)
        usage = {"calls": meter.calls, "denied": meter.denied,
                 "child_exit": child.returncode if child else None, "timeout": timeout_error,
                 "prompt_tokens": meter.input_used,
                 "completion_tokens": sum(row.get("output") or 0 for row in meter.calls),
                 "limits": {"calls": MAX_CALLS, "output_per_call": MAX_OUTPUT,
                            "stop_input_reported": STOP_INPUT, "max_input_reported": MAX_INPUT,
                            "seconds": DEADLINE},
                 "accounting": "input tokens reported after each response; no pre-send token reservation"}
    base._write(root / "cloud_usage.json", usage)
    if (child is None or child.returncode or meter.denied or not meter.calls or
            any(row["status"] != "metered" for row in meter.calls) or meter.input_used > MAX_INPUT):
        raise ValueError("Cloud teacher failed or exceeded the preregistered budget")
    study = base._read(root / "generation.stdout")
    _verify_teacher_receipt(study, meter.calls)
    base._write(root / "candidate.json", {
        "candidate_id": study["candidate"]["candidate_id"],
        "candidate_receipt_sha256": base._sha(root / "generation.stdout"),
        "generation_seconds": time.monotonic() - started,
        "teacher_usage_sha256": base._sha(root / "cloud_usage.json"),
    })


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "generate", "evaluate"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--frozen-sha256")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.phase == "prepare":
        base.prepare_inputs(root)
        print(base._sha(root / "frozen.json"))
    elif not args.frozen_sha256:
        parser.error("--frozen-sha256 from prepare is required for inference")
    elif args.phase == "generate":
        generate(root, args.frozen_sha256)
    else:
        base.evaluate(root, args.frozen_sha256)


if __name__ == "__main__":
    main()
