"""One opt-in Cloud-taught, local-executor ZIP transfer experiment."""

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


PANEL = Path(__file__).with_name("zip_metadata_v10_preregistered.json")
PANEL_HASH = "d277ff8912341aa6552853de96cfec7f9ab8b69f0cfede060af56b76994c2899"
ARCHIVE_HASHES = {
    "practice": "f7fecbf9334705ee33e9b73cdf8a1386cbd300bc7d1e0dd90007b3d80044b07c",
    "transfer": "c37529c8a7320651479b0a7c5383457d7299086d6dd5d5f24457890850322a00",
    "canary": "42168641b8ed08c048081fa08697a29a13696230fa25a0c1aeb6135b42b2574d",
}
TEACHER = "gpt-oss:120b-cloud"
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
                with meter.lock:
                    if (len(meter.calls) >= MAX_CALLS or meter.input_used >= STOP_INPUT
                            or time.monotonic() - meter.started >= DEADLINE):
                        meter.denied += 1
                        return self.send_json(429, b'{"error":"teaching budget reached"}')
                    row = {"status": "sent"}
                    meter.calls.append(row)
                payload.update(model=TEACHER, stream=False, think=False, max_tokens=MAX_OUTPUT)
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
                    valid = (type(prompt) is int and type(completion) is int
                             and 0 <= completion <= MAX_OUTPUT and finish == "stop")
                    with meter.lock:
                        row.update(status="metered" if valid else "unverified",
                                   input=prompt, output=completion, finish_reason=finish)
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
    if study["status"] != "candidate" or study["model"] != TEACHER:
        raise ValueError("Cloud teacher did not produce the declared candidate")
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
