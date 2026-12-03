"""Three real dispatcher workers survive a kill before verified synthesis."""

from __future__ import annotations

import json
import os
import re
import signal
import threading
from collections import Counter

import pytest

from tests.e2e.core.kanban._helpers import Board
from tests.fakes.fake_llm_provider import FakeLLMServer, Hang, Text, ToolCall
from tests.waiting import wait_until


pytestmark = [
    pytest.mark.platforms("posix"),
    pytest.mark.live_system_guard_bypass,
]

_TASK_RE = re.compile(r"work kanban task (t_[0-9a-f]+)")


class SwarmModel:
    def __init__(self) -> None:
        self.workers: list[str] = []
        self.verifier = ""
        self.synthesizer = ""
        self.calls: Counter[str] = Counter()
        self.seen: set[str] = set()
        self.release = threading.Event()
        self.verifier_release = threading.Event()
        self.synthesis_release = threading.Event()
        self.synth_seen = threading.Event()
        self._lock = threading.Lock()

    def __call__(self, record: dict):
        messages = record["body"]["messages"]
        match = next((m for m in (_TASK_RE.search(str(item.get("content"))) for item in messages) if m), None)
        assert match, "dispatcher worker prompt did not identify its Kanban card"
        task_id = match.group(1)
        if messages[-1].get("role") == "tool":
            return Text("Kanban handoff recorded")
        with self._lock:
            self.calls[task_id] += 1
            attempt = self.calls[task_id]
            if task_id in self.workers:
                self.seen.add(task_id)

        if task_id in self.workers:
            if task_id == self.workers[0] and attempt == 1:
                return Hang(60)
            if attempt == 1 and not self.release.wait(90):
                raise AssertionError("parallel worker was never released")
            return ToolCall("kanban_complete", {
                "summary": f"worker result for {task_id}",
                "metadata": {"fact": {"task_id": task_id, "value": "observed"}},
            })
        if task_id == self.verifier:
            assert self.verifier_release.wait(90), "verifier was never released"
            return ToolCall("kanban_complete", {
                "summary": "all three worker results reviewed",
                "metadata": {"gate": "pass", "worker_ids": self.workers},
            })
        assert task_id == self.synthesizer, task_id
        self.synth_seen.set()
        assert self.synthesis_release.wait(90), "synthesizer was never released"
        context = json.dumps(messages)
        assert all(f"worker result for {worker}" in context for worker in self.workers)
        assert "all three worker results reviewed" in context
        return ToolCall("kanban_complete", {
            "summary": "verified synthesis of three worker results",
            "metadata": {"synthesis": {"worker_ids": self.workers, "verifier_id": self.verifier}},
        })


def test_three_real_workers_recover_one_kill_before_verified_synthesis(tmp_path):
    model = SwarmModel()
    with FakeLLMServer(model) as server:
        board = Board(tmp_path, server.base_url, extra_config=(
            "kanban:\n"
            "  dispatch_in_gateway: false\n"
            "  max_in_progress: 6\n"
            "  max_in_progress_per_profile: 6\n"
        ), env_extra={"NARA_KANBAN_CLAIM_TTL_SECONDS": "3"})
        try:
            swarm = board.cli_json(
                "swarm", "Collect three independent facts and synthesize them",
                "--worker", "default:Fact A", "--worker", "default:Fact B",
                "--worker", "default:Fact C", "--verifier", "default",
                "--synthesizer", "default",
            )
            model.workers = swarm["worker_ids"]
            model.verifier = swarm["verifier_id"]
            model.synthesizer = swarm["synthesizer_id"]

            spawned = board.dispatch("--max", "3")
            assert {item["task_id"] for item in spawned["spawned"]} == set(model.workers)
            wait_until(lambda: len(model.seen) == 3, timeout=90, what="three concurrent worker requests")
            pids = [board.task(task_id)["worker_pid"] for task_id in model.workers]
            assert all(pids) and len(set(pids)) == 3, pids
            assert all(board.task(task_id)["status"] == "running" for task_id in model.workers)

            os.kill(int(pids[0]), signal.SIGKILL)
            model.release.set()

            def workers_complete() -> bool:
                board.dispatch("--max", "3", "--failure-limit", "5")
                return all(board.task(task_id)["status"] == "done" for task_id in model.workers)

            wait_until(workers_complete, timeout=120, interval=0.5,
                       what="killed worker reclaimed and all three worker cards completed")
            victim_runs = board.runs(model.workers[0])
            assert [run["outcome"] for run in victim_runs] == ["crashed", "completed"]
            assert model.calls[model.workers[0]] == 2
            assert all(model.calls[task_id] == 1 for task_id in model.workers[1:])
            assert all(len(board.events(task_id, "completed")) == 1 for task_id in model.workers)
            assert board.task(model.verifier)["status"] in {"ready", "running"}
            assert board.task(model.synthesizer)["status"] == "todo"
            assert not model.synth_seen.is_set()
            model.verifier_release.set()

            def verifier_complete() -> bool:
                board.dispatch("--max", "1")
                return board.task(model.verifier)["status"] == "done"

            wait_until(verifier_complete, timeout=90, interval=0.5, what="verifier handoff")
            assert board.task(model.synthesizer)["status"] in {"ready", "running"}
            model.synthesis_release.set()

            def synthesis_complete() -> bool:
                board.dispatch("--max", "1")
                return board.task(model.synthesizer)["status"] == "done"

            wait_until(synthesis_complete, timeout=90, interval=0.5, what="structured synthesis")
            final_run = board.runs(model.synthesizer)[-1]
            assert final_run["outcome"] == "completed"
            assert json.loads(final_run["metadata"])["synthesis"] == {
                "worker_ids": model.workers, "verifier_id": model.verifier,
            }
            assert all(model.calls[task_id] == 1 for task_id in (model.verifier, model.synthesizer))
        finally:
            model.release.set()
            model.verifier_release.set()
            model.synthesis_release.set()
            board.kill_workers()
