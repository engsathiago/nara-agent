"""The installed memory provider survives process boundaries and keeps provenance."""

import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

from tests.waiting import wait_until


def _request(port, token, operation, payload=None, item_id=None):
    suffix = f"/{item_id}" if item_id else ""
    body = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(
        f"http://127.0.0.1:{port}/v1/memory/{operation}{suffix}",
        data=body,
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as exc:
        return exc.code, json.load(exc)


def _run_store_process(env, action, *args):
    script = (
        "import json, sys\n"
        "from pathlib import Path\n"
        "from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore\n"
        "store = TemporalMemoryStore(Path(sys.argv[1]) / 'memories' / 'nara-temporal.db')\n"
        "if sys.argv[2] == 'add':\n"
        "    print(json.dumps(store.add(sys.argv[3], layer='semantic', source_type='verified_mission', "
        "source_ref='mission:heldout', scope='project:nara', status='active')))\n"
        "elif sys.argv[2] == 'promote':\n"
        "    print(json.dumps(store.promote(sys.argv[3])))\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", script, env["NARA_HOME"], action, *args],
        env=env, capture_output=True, text=True, check=True, timeout=20,
    )
    return json.loads(result.stdout)


def _serve(env, port, clients):
    return subprocess.Popen(
        [sys.executable, "-m", "nara_cli.main", "nara_temporal", "serve",
         "--clients-file", str(clients), "--port", str(port)],
        env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        start_new_session=os.name == "posix",
    )


def _stop(process):
    process.terminate()
    try:
        process.communicate(timeout=10)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate(timeout=10)


def test_installed_gateway_recalls_corrected_fact_after_process_restart(tmp_path):
    import extensions.nara_temporal_memory.nara_temporal as provider_source

    profile = tmp_path / "profile"
    plugin = profile / "plugins" / "nara_temporal"
    plugin.parent.mkdir(parents=True)
    shutil.copytree(Path(provider_source.__file__).parent, plugin)
    (profile / "config.yaml").write_text("memory:\n  provider: nara_temporal\n", encoding="utf-8")
    clients = tmp_path / "clients.json"
    clients.write_text(json.dumps({"clients": [
        {"id": "author", "token_sha256": hashlib.sha256(b"author-token").hexdigest(),
         "scope": "project:nara", "permissions": ["read", "propose"]},
        {"id": "reader", "token_sha256": hashlib.sha256(b"reader-token").hexdigest(),
         "scope": "project:nara", "permissions": ["read"]},
    ]}), encoding="utf-8")
    if os.name == "posix":
        clients.chmod(0o600)
    env = {**os.environ, "NARA_HOME": str(profile)}
    original = _run_store_process(env, "add", "The Nara heldout protocol is amber")

    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]

    first = _serve(env, port, clients)
    try:
        assert wait_until(lambda: first.poll() is not None or _ready(port), timeout=20)
        assert first.poll() is None, first.stderr.read()
        status, found = _request(port, "reader-token", "search", {"query": "heldout protocol amber"})
        assert status == 200
        assert [item["memory_id"] for item in found["items"]] == [original["memory_id"]]
        receipt_id = found["receipt_id"]
        status, proposed = _request(port, "author-token", "correct", {
            "memory_id": original["memory_id"], "content": "The Nara heldout protocol is violet",
            "source_ref": "operator:revision-2",
        })
        assert status == 200
        assert proposed["status"] == "candidate"
        assert proposed["supersedes_id"] == original["memory_id"]
        status, before = _request(port, "reader-token", "search", {"query": "heldout protocol"})
        assert status == 200
        assert [item["memory_id"] for item in before["items"]] == [original["memory_id"]]
    finally:
        _stop(first)

    _run_store_process(env, "promote", proposed["memory_id"])
    second = _serve(env, port, clients)
    try:
        assert wait_until(lambda: second.poll() is not None or _ready(port), timeout=20)
        assert second.poll() is None, second.stderr.read()
        status, after = _request(port, "reader-token", "search", {"query": "heldout protocol violet"})
        assert status == 200
        assert [item["memory_id"] for item in after["items"]] == [proposed["memory_id"]]
        status, old = _request(port, "reader-token", "get", item_id=original["memory_id"])
        assert status == 200
        assert old["valid_to"] is not None
        assert proposed["memory_id"] in old["superseded_by"]
        assert old["source_ref"] == "mission:heldout"
        status, receipt = _request(port, "reader-token", "receipt", item_id=receipt_id)
        assert status == 200
        assert receipt["memory_ids"] == [original["memory_id"]]
        assert _request(port, "author-token", "receipt", item_id=receipt_id)[0] == 404
    finally:
        _stop(second)


def _ready(port):
    try:
        _request(port, "reader-token", "search", {"query": "readiness"})
        return True
    except OSError:
        return False
