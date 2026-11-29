"""A tool claim cannot close a computer-control mission without observed state."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import urllib.request

from evals.computer_control_gate.run_gate import run_gate
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore


def _fixture_call(*, submit: bool):
    calls: list[str] = []

    def call(name: str, args: dict, _task_id: str) -> dict:
        calls.append(name)
        if name == "terminal":
            digest = hashlib.sha256((Path(args["workdir"]) / "page.html").read_bytes()).hexdigest()
            return {"exit_code": 0, "output": digest}
        assert name == "browser_exec"
        address = re.search(r"http://127\.0\.0\.1:\d+/", args["code"])
        assert address is not None
        url = address.group()
        if len([item for item in calls if item == "browser_exec"]) == 1:
            if submit:
                with urllib.request.urlopen(urllib.request.Request(url + "record", data=b"",
                                                                method="POST"), timeout=5) as response:
                    assert b"nara-owned-commit:1" in response.read()
            return {"success": True, "output": "nara-owned-commit:1"}
        with urllib.request.urlopen(url + "state", timeout=5) as response:
            state = json.load(response)
        return {"success": True, "output": json.dumps(state)}

    return call, calls


def test_independent_post_and_resume_complete_one_mission(tmp_path: Path) -> None:
    call, calls = _fixture_call(submit=True)
    restarts = []

    result = run_gate(tmp_path / "gate", tool_call=call,
                      restart_browser=lambda: restarts.append(True))

    assert result["status"] == "passed"
    assert result["mission_status"] == "completed"
    assert result["independent_submissions"] == 1
    assert calls == ["terminal", "browser_exec", "browser_exec"]
    assert restarts == [True]
    assert result["artifact_id"].startswith("sha256:")


def test_browser_claim_without_server_post_cannot_complete(tmp_path: Path) -> None:
    call, _calls = _fixture_call(submit=False)

    result = run_gate(tmp_path / "gate", tool_call=call, restart_browser=lambda: None)

    assert result["status"] == "blocked"
    assert "independently observed POST" in result["reason"]
    assert result["mission_status"] == "failed"
    missions = MissionStore(tmp_path / "gate" / "missions.db")
    assert missions.reconstruct("owned-computer-control-v1").status.value == "failed"
    receipt = ReceiptStore(missions).get("owned-computer-control-v1", "browser-submit")
    assert receipt is not None and receipt.effect_status.value == "failed"
