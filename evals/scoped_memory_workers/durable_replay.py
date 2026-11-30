"""Two clean interpreters, one synthetic profile, one dispatch envelope, offline replay."""

import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

SESSION = "fixture-durable-parent"
CALL = "fixture-read-envelope"
GOAL = "Read your first assigned record and answer with its exact label only."
LABEL = "SYNTHETIC-JADE-472"
RECORD = "fixture-jade-record"


def child(home, phase):
    requests = []
    connections = []

    def observe(event, args):
        if event == "http.client.send":
            data = args[1]
            if isinstance(data, bytes) and data.startswith(b"POST "):
                requests.append(data.split(b" ", 2)[1].decode())
        if event == "socket.connect":
            address = args[1]
            connections.append(str(address))
            if phase == "replay" or address != ("127.0.0.1", 11434):
                raise PermissionError("Fixture permits Ollama only during initial inference")

    sys.addaudithook(observe)
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB
    from run_agent import AIAgent

    if phase == "initial":
        store = TemporalMemoryStore(home / "memories" / "nara-temporal.db")
        store.add(LABEL, memory_id=RECORD, layer="semantic", source_type="fixture",
                  source_ref="fixture", status="active")
        config = {"session_id": SESSION, "backend": "ollama-local-text", "model": "qwen3.5:4b",
                  "workers": {GOAL: {"toolsets": ["memory_get"], "memory_ids": [RECORD]}}}
        (home / "config.yaml").write_text(json.dumps({"delegation": {"scoped_memory_workers": config}}))
    db = SessionDB(db_path=home / "state.db")
    parent = AIAgent(provider="custom", base_url="http://127.0.0.1:1/v1", api_key="fixture",
                     model="fixture-parent", session_db=db, session_id=SESSION, platform="cli",
                     quiet_mode=True, skip_background_review=True)
    setup_attempts = len(connections)
    try:
        result = json.loads(parent._invoke_tool("delegate_task", {"goal": GOAL}, "fixture-task", tool_call_id=CALL))
        dispatch_attempts = connections[setup_attempts:]
    finally:
        parent.close()
        db.close()
    return {"pid": os.getpid(), "connection_attempts": connections, "dispatch_connection_attempts": dispatch_attempts,
            "http_posts": requests, "result": result}


def run():
    with tempfile.TemporaryDirectory() as temp:
        home = Path(temp).resolve()
        env = {"HOME": str(home), "NARA_HOME": str(home), "PATH": os.defpath, "LANG": "C.UTF-8"}
        receipts = []
        for phase in ("initial", "replay"):
            subprocess.run([sys.executable, "-m", __spec__.name, phase], env=env, check=True, timeout=180)
            receipts.append(json.loads((home / f"{phase}.json").read_text()))
    initial, replay = receipts
    first, = initial["result"]["results"]
    second, = replay["result"]["results"]
    expected = {RECORD: hashlib.sha256(LABEL.encode()).hexdigest()}
    passed = (initial["pid"] != replay["pid"] and first["status"] == "completed"
              and first["read_evidence"] == expected and first["summary"] == LABEL
              and initial["http_posts"].count("/api/chat") == first["api_calls"] > 0
              and second == {**first, "replayed": True, "new_api_calls": 0}
              and not replay["http_posts"] and not replay["dispatch_connection_attempts"])
    return {"parent_session": SESSION, "tool_call_id": CALL, "initial": initial, "replay": replay,
            "fixture_passed": passed}


if __name__ == "__main__":
    if len(sys.argv) == 1:
        receipt = run()
        print(json.dumps(receipt, indent=2))
        raise SystemExit(0 if receipt["fixture_passed"] else 1)
    phase = sys.argv[1]
    home = Path(os.environ["NARA_HOME"])
    (home / f"{phase}.json").write_text(json.dumps(child(home, phase)))
