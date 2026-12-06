"""One opt-in Cloud-taught, Cloud-executed ZIP v12 transfer experiment."""

from __future__ import annotations

import argparse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from threading import Lock, Thread
import time
from urllib.request import ProxyHandler, Request, build_opener, urlopen

from evals.generated_curriculum import run_zip_v9 as base


PANEL = Path(__file__).with_name("zip_metadata_v12_preregistered.json")
PANEL_HASH = "5a0929a29f02de9282a775d802c399447ec7b7de24eb56193f7f5a1f9593d7fc"
ARCHIVE_HASHES = {
    "practice": "91ad2dd02a0d0bbf23bd486f1eaf1a456c16af3749f8305e16a74ba275b7ce30",
    "transfer": "ccf4dec9d8b23f4b7f06d3353aebd73dd7a4d36c03891ebad50305a1b889ef3c",
    "canary": "d08f4ceb3e94672aaac50636316e612d5f4c8ed271e397937c1f39920bde6254",
}
TEACHER = "gpt-oss:120b-cloud"
REPORTED_MODELS = frozenset({TEACHER, "gpt-oss:120b"})
TEACHER_BUDGET = {"calls": 2, "output_per_call": 1024, "request_bytes": 64000,
                  "total_request_bytes": 128000, "stop_input_reported": 15000,
                  "max_input_reported": 22000, "seconds": 90, "upstream_seconds": 60}
EXECUTOR_BUDGET = {"calls": 12, "output_per_call": 768, "request_bytes": 64000,
                   "total_request_bytes": 400000, "stop_input_reported": 100000,
                   "max_input_reported": 120000, "seconds": 510, "upstream_seconds": 60}
MAX_CALLS = TEACHER_BUDGET["calls"]  # kept for the v11-compatible meter tests
MAX_OUTPUT = TEACHER_BUDGET["output_per_call"]
DEADLINE = TEACHER_BUDGET["seconds"]

base.PANEL = PANEL
base.PANEL_HASH = PANEL_HASH
base.ARCHIVE_HASHES = ARCHIVE_HASHES
base.MODEL = TEACHER
base.MODEL_HASH = "ac7f7a1e778577c4418f6a25e46e0b45dced6746c75422d4b343aa1495a022ed"
base.REMAINING_SECONDS = 600
base.OBJECTIVE = (
    "Study how to inspect individual ZIP member records without extraction. Write a JSON manifest "
    "with exactly files (sorted literal regular-member names, retaining duplicate names), "
    "total_file_bytes (sum of uncompressed bytes from each ZipInfo record, even if names repeat), "
    "and directory_count. Do not use getinfo(name) to calculate duplicate-member sizes."
)


class Meter:
    """Bound both Cloud phases before each send and retain reported usage."""

    def __init__(self, budget: dict = TEACHER_BUDGET,
                 upstream_url: str = "http://127.0.0.1:11434/v1/chat/completions"):
        self.budget = budget.copy()
        self.phase = "teacher" if budget == TEACHER_BUDGET else "executor"
        self.upstream_url = upstream_url
        self.started = time.monotonic()
        self.lock = Lock()
        self.calls: list[dict] = []
        self.denied = 0
        self.input_used = 0
        self.request_bytes_used = 0
        self.invalid = False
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
                if size < 1 or size > meter.budget["request_bytes"]:
                    with meter.lock:
                        meter.denied += 1
                    return self.send_json(413, b'{"error":"request too large"}')
                try:
                    payload = json.loads(self.rfile.read(size))
                except ValueError:
                    return self.send_json(400, b'{"error":"invalid request"}')
                if payload.get("model") != TEACHER:
                    with meter.lock:
                        meter.denied += 1
                    return self.send_json(422, b'{"error":"unexpected wire model"}')
                if payload.get("stream") is True:
                    with meter.lock:
                        meter.denied += 1
                    return self.send_json(422, b'{"error":"streaming is not metered"}')
                payload.update(stream=False, think=False, temperature=0.0,
                               max_tokens=meter.budget["output_per_call"])
                payload.pop("max_completion_tokens", None)
                request_body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
                with meter.lock:
                    if (meter.invalid or len(meter.calls) >= meter.budget["calls"]
                            or meter.input_used >= meter.budget["stop_input_reported"]
                            or meter.request_bytes_used + len(request_body) > meter.budget["total_request_bytes"]
                            or len(request_body) > meter.budget["request_bytes"]
                            or time.monotonic() - meter.started >= meter.budget["seconds"]):
                        meter.denied += 1
                        return self.send_json(429, b'{"error":"cloud budget reached"}')
                    meter.request_bytes_used += len(request_body)
                    row = {"status": "sent", "wire_model": payload["model"],
                           "request_bytes": len(request_body), "wire_temperature": 0.0,
                           "stream": False}
                    meter.calls.append(row)
                request = Request(meter.upstream_url,
                                  request_body, {"Content-Type": "application/json"})
                try:
                    with build_opener(ProxyHandler({})).open(request,
                            timeout=max(1, min(meter.budget["upstream_seconds"],
                                              meter.budget["seconds"] - (time.monotonic() - meter.started)))) as response:
                        body = response.read()
                    result = json.loads(body)
                    usage = result.get("usage") or {}
                    prompt, completion = usage.get("prompt_tokens"), usage.get("completion_tokens")
                    finish = (result.get("choices") or [{}])[0].get("finish_reason")
                    reported_model = result.get("model")
                    valid = (type(prompt) is int and type(completion) is int
                             and 0 <= completion <= meter.budget["output_per_call"]
                             and finish in ({"stop"} if meter.phase == "teacher" else {"stop", "tool_calls"})
                             and isinstance(reported_model, str)
                             and reported_model in REPORTED_MODELS)
                    with meter.lock:
                        row.update(status="metered" if valid else "unverified",
                                   input=prompt, output=completion, finish_reason=finish,
                                   reported_model=reported_model,
                                   elapsed_seconds=time.monotonic() - meter.started)
                        if type(prompt) is int and prompt >= 0:
                            meter.input_used += prompt
                        if not valid:
                            meter.invalid = True
                    self.send_json(200 if valid else 502,
                                   body if valid else b'{"error":"unverified generation usage"}')
                except Exception as exc:
                    with meter.lock:
                        row.update(status=type(exc).__name__, elapsed_seconds=time.monotonic() - meter.started)
                        meter.invalid = True
                    self.send_json(502, b'{"error":"teaching backend unavailable"}')

        return Handler

    def receipt(self):
        return {"calls": self.calls, "denied": self.denied,
                "prompt_tokens": self.input_used,
                "completion_tokens": sum(row.get("output") or 0 for row in self.calls),
                "request_bytes": self.request_bytes_used, "limits": self.budget,
                "accounting": "request bytes reserved before send; exact input tokens reported after response"}

    def valid(self):
        return (not self.invalid and not self.denied and bool(self.calls)
                and all(row["status"] == "metered" for row in self.calls)
                and all(row["elapsed_seconds"] <= self.budget["seconds"] for row in self.calls)
                and self.input_used <= self.budget["max_input_reported"])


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


def _verify_teacher_generation(root: Path) -> tuple[dict, dict]:
    """Reject altered or unmetered teaching evidence before any evaluation HTTP."""
    candidate = base._read(root / "candidate.json")
    base._require_hash(root / "cloud_usage.json", candidate["teacher_usage_sha256"])
    base._require_hash(root / "generation.stdout", candidate["candidate_receipt_sha256"])
    teacher = base._read(root / "cloud_usage.json")
    study = base._read(root / "generation.stdout")
    calls = teacher.get("calls")
    if not isinstance(calls, list) or not 1 <= len(calls) <= TEACHER_BUDGET["calls"]:
        raise ValueError("Cloud teacher call count differs from preregistration")
    _verify_teacher_receipt(study, calls)
    reported_usage = study.get("usage") or {}
    if (candidate["candidate_id"] != study["candidate"]["candidate_id"]
            or study.get("provider") != "custom"
            or teacher.get("limits") != TEACHER_BUDGET
            or teacher.get("child_exit") != 0 or teacher.get("timeout") is not None
            or teacher.get("denied") != 0
            or any(row.get("status") != "metered" or row.get("finish_reason") != "stop"
                   or row.get("wire_temperature") != 0.0 or row.get("stream") is not False
                   or type(row.get("input")) is not int or row["input"] < 0
                   or type(row.get("output")) is not int
                   or not 0 <= row["output"] <= TEACHER_BUDGET["output_per_call"]
                   or type(row.get("request_bytes")) is not int
                   or not 0 < row["request_bytes"] <= TEACHER_BUDGET["request_bytes"]
                   or type(row.get("elapsed_seconds")) not in (int, float)
                   or not math.isfinite(row["elapsed_seconds"])
                   or not 0 <= row["elapsed_seconds"] <= TEACHER_BUDGET["seconds"]
                   for row in calls)
            or teacher.get("prompt_tokens") != sum(row["input"] for row in calls)
            or teacher.get("completion_tokens") != sum(row["output"] for row in calls)
            or teacher.get("request_bytes") != sum(row["request_bytes"] for row in calls)
            or reported_usage.get("input_tokens") != teacher["prompt_tokens"]
            or reported_usage.get("output_tokens") != teacher["completion_tokens"]
            or reported_usage.get("total_tokens") != (teacher["prompt_tokens"]
                                                      + teacher["completion_tokens"])
            or teacher["prompt_tokens"] > TEACHER_BUDGET["max_input_reported"]
            or teacher["request_bytes"] > TEACHER_BUDGET["total_request_bytes"]):
        raise ValueError("Cloud teacher usage or candidate differs from preregistration")
    return teacher, candidate


def _evaluation_total_budget(frozen: dict, candidate: dict) -> float:
    """Feed v9's subtractive deadline without exceeding either v12 wall budget."""
    prep = frozen["prepare_seconds"]
    generation = candidate["generation_seconds"]
    if any(type(value) not in (int, float) or not math.isfinite(value) or value < 0
           for value in (prep, generation)):
        raise ValueError("invalid preparation or generation duration")
    return min(TEACHER_BUDGET["seconds"] + EXECUTOR_BUDGET["seconds"],
               prep + generation + EXECUTOR_BUDGET["seconds"])


def prepare_inputs(root: Path) -> None:
    """Freeze new cases and evaluator bytes with a runtime-only metered endpoint."""
    base.prepare_inputs(root)
    frozen_path = root / "frozen.json"
    frozen = base._read(frozen_path)
    endpoint_file = root / "meter_endpoint.txt"
    endpoint_expression = f"open({str(endpoint_file)!r}, encoding='ascii').read().strip()"
    for mode in ("transfer", "canary"):
        path = root / "protocol" / f"{mode}.py"
        source = path.read_text(encoding="utf-8")
        old_url = "'base_url': 'http://127.0.0.1:11434/v1'"
        old_streaming = '"skills": {"inline_shell": False},'
        if source.count(old_url) != 1 or source.count(old_streaming) != 1:
            raise ValueError("evaluator endpoint or streaming template changed")
        source = source.replace(old_url, f"'base_url': {endpoint_expression}")
        source = source.replace(old_streaming,
                                '"skills": {"inline_shell": False}, "model": {"streaming": False},')
        path.write_text(source, encoding="utf-8")
        frozen["evaluators"][mode] = base._sha(path)
    frozen["executor_route"] = {"model": TEACHER, "temperature": 0.0, "streaming": False,
                                "meter_endpoint_file": str(endpoint_file)}
    base._write(frozen_path, frozen)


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
    usage = {**meter.receipt(), "child_exit": child.returncode if child else None,
             "timeout": timeout_error}
    base._write(root / "cloud_usage.json", usage)
    if child is None or child.returncode or not meter.valid():
        raise ValueError("Cloud teacher failed or exceeded the preregistered budget")
    study = base._read(root / "generation.stdout")
    _verify_teacher_receipt(study, meter.calls)
    base._write(root / "candidate.json", {
        "candidate_id": study["candidate"]["candidate_id"],
        "candidate_receipt_sha256": base._sha(root / "generation.stdout"),
        "generation_seconds": time.monotonic() - started,
        "teacher_usage_sha256": base._sha(root / "cloud_usage.json"),
    })


def evaluate(root: Path, frozen_digest: str) -> None:
    frozen = base._verify(root, frozen_digest)
    if frozen.get("executor_route") != {"model": TEACHER, "temperature": 0.0, "streaming": False,
                                        "meter_endpoint_file": str(root / "meter_endpoint.txt")}:
        raise ValueError("executor route differs from frozen configuration")
    if not (root / "candidate.json").is_file() or (root / "meter_endpoint.txt").exists():
        raise ValueError("candidate missing or evaluation already started")
    teacher, candidate = _verify_teacher_generation(root)
    base.REMAINING_SECONDS = _evaluation_total_budget(frozen, candidate)
    endpoint_file = root / "meter_endpoint.txt"
    meter = Meter(EXECUTOR_BUDGET)
    try:
        with meter:
            endpoint_file.write_text(meter.endpoint, encoding="ascii")
            try:
                base.evaluate(root, frozen_digest)
            finally:
                endpoint_file.unlink(missing_ok=True)
    finally:
        base._write(root / "executor_usage.json", meter.receipt())
        base._write(root / "total_cloud_usage.json", {
            "calls": len(teacher["calls"]) + len(meter.calls),
            "prompt_tokens_reported": teacher["prompt_tokens"] + meter.input_used,
            "completion_tokens_reported": teacher["completion_tokens"]
                                          + sum(row.get("output") or 0 for row in meter.calls),
            "request_bytes_reserved": teacher["request_bytes"] + meter.request_bytes_used,
            "limits": {"calls": TEACHER_BUDGET["calls"] + EXECUTOR_BUDGET["calls"],
                       "max_input_reported": TEACHER_BUDGET["max_input_reported"]
                                             + EXECUTOR_BUDGET["max_input_reported"],
                       "output_tokens_max": (TEACHER_BUDGET["calls"] * TEACHER_BUDGET["output_per_call"]
                                             + EXECUTOR_BUDGET["calls"] * EXECUTOR_BUDGET["output_per_call"]),
                       "request_bytes": TEACHER_BUDGET["total_request_bytes"]
                                        + EXECUTOR_BUDGET["total_request_bytes"],
                       "seconds": TEACHER_BUDGET["seconds"] + EXECUTOR_BUDGET["seconds"]},
        })
    if not meter.valid():
        report = base._read(root / "result.json")
        report["status"] = "invalid_cloud_meter"
        base._write(root / "result.json", report)
        raise ValueError("Cloud executor failed or exceeded the preregistered budget")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("prepare", "generate", "evaluate"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--frozen-sha256")
    args = parser.parse_args()
    root = args.root.resolve()
    if args.phase == "prepare":
        prepare_inputs(root)
        print(base._sha(root / "frozen.json"))
    elif not args.frozen_sha256:
        parser.error("--frozen-sha256 from prepare is required for inference")
    elif args.phase == "generate":
        generate(root, args.frozen_sha256)
    else:
        evaluate(root, args.frozen_sha256)


if __name__ == "__main__":
    main()
