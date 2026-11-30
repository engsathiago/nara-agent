"""Independent supervisors share durable admissions; a lost inference is never reissued."""

from concurrent.futures import ThreadPoolExecutor
import json
import multiprocessing
import os
from pathlib import Path
from types import SimpleNamespace

from tools.delegate_memory_journal import WorkerJournal


def _supervise(directory, mode):
    from tools import delegate_memory_reader as reader

    home = Path(directory)
    calls = home / "fixture-calls.txt"
    plans = [(g, ("fixture-id",)) for g in ("first", "second", "third")]
    parent = SimpleNamespace(session_id="s", is_interrupted=False)
    def preflight(_):
        if mode == "offline":
            raise OSError("synthetic backend offline")
    reader._verify_model = preflight

    def run(broker, grant, model, steps):
        with calls.open("a") as stream:
            stream.write(grant.mission + "\n")
        if mode == "crash" and grant.mission == "second":
            os._exit(57)
        return {"worker_id": grant.worker_id, "status": "error", "api_calls": 1, "read_evidence": {}}

    reader._run = run
    result = reader._dispatch_plans(home, plans, parent, "fixture", 2, "call")
    (home / "receipt.json").write_text(result)


def test_restart_replays_terminal_refuses_ambiguous_and_starts_remaining(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    for mode, exit_code in (("crash", 57), ("offline", 0), ("recover", 0)):
        proc = ctx.Process(target=_supervise, args=(str(tmp_path), mode))
        proc.start()
        proc.join(timeout=30)
        assert proc.exitcode == exit_code
        if mode == "offline":
            rows = json.loads((tmp_path / "receipt.json").read_text())["results"]
            assert rows[0]["replayed"] and rows[1]["status"] == "indeterminate"
            assert rows[2]["status"] == "not_started"
    assert (tmp_path / "fixture-calls.txt").read_text().splitlines() == ["first", "second", "third"]
    first, second, third = json.loads((tmp_path / "receipt.json").read_text())["results"]
    assert first["replayed"] and first["new_api_calls"] == 0
    assert second["status"] == "indeterminate" and second["new_api_calls"] == 0
    assert third["api_calls"] == 1 and not third.get("replayed")


def test_concurrent_supervisors_claim_one_worker_once(tmp_path):
    def claim(_):
        journal = WorkerJournal(tmp_path, "s", "id", [("goal", ["one"])], "model", 4)
        return journal.existing(0, claim=True)

    with ThreadPoolExecutor(max_workers=8) as pool:
        results = list(pool.map(claim, range(8)))
    assert results.count(None) == 1
    assert all(x["status"] == "indeterminate" for x in results if x is not None)
