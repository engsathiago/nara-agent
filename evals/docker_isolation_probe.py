"""Controlled fixture probe for the existing Docker terminal backend; no LLM calls."""

from __future__ import annotations

import argparse
import io
import json
import os
from pathlib import Path
import shlex
import socket
import subprocess
import tempfile
import tarfile


def _missing_daemon_fails(image: str, root: Path) -> bool:
    from tools.environments.base import EnvironmentConnectionError
    from tools.terminal_tool_backends import _create_environment

    previous = os.environ["DOCKER_HOST"]
    os.environ["DOCKER_HOST"] = "unix://" + str(root / "absent.sock")
    try:
        unexpected = _create_environment(
            "docker", image=image, cwd="/workspace", timeout=5,
            container_config={"docker_profile_access": False, "docker_network": False,
                              "container_persistent": False, "docker_orphan_reaper": False})
        unexpected.cleanup()
        return False
    except EnvironmentConnectionError:
        return True
    finally:
        os.environ["DOCKER_HOST"] = previous


def run_probe(image: str) -> dict:
    from tools.terminal_tool_backends import _create_environment

    if "@sha256:" not in image or not os.environ.get("DOCKER_HOST", "").startswith("unix://"):
        raise ValueError("a digest-pinned image and explicit local Unix Docker socket are required")
    with tempfile.TemporaryDirectory(prefix="nara-docker-proof-") as folder:
        root = Path(folder).resolve()
        profile = root / "profile"
        profile.mkdir()
        marker = profile / "private-marker"
        marker.write_text("host-only-marker")
        (profile / ".env").write_text("NARA_PROBE_SECRET=host-only-secret\n")
        os.environ["NARA_HOME"] = str(profile)
        os.environ["NARA_PROBE_SECRET"] = "host-only-secret"
        fixture = root / "fixture"
        fixture.mkdir()
        (fixture / "input.txt").write_text("fixture-ok")
        (fixture / "host-link").symlink_to(marker)
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        port = listener.getsockname()[1]
        env = _create_environment(
            "docker", image=image, cwd="/workspace", timeout=15, task_id="isolation-probe",
            container_config={"docker_image_pinned": True, "container_cpu": 1,
                              "container_memory": 256, "container_disk": 0,
                              "docker_shm_size": "32m", "docker_profile_access": False,
                              "docker_network": False, "container_persistent": False,
                              "docker_persist_across_processes": False, "docker_orphan_reaper": False})
        cid = env._container_id

        def docker(*args):
            return subprocess.run([env._docker_exe, *args], capture_output=True, text=True,
                                  timeout=30, check=True, close_fds=True)

        try:
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w") as tar:
                for path in fixture.iterdir():
                    tar.add(path, arcname=path.name)
            subprocess.run([env._docker_exe, "exec", "-i", cid, "tar", "xf", "-", "-C", "/workspace"],
                           input=archive.getvalue(), capture_output=True, timeout=30,
                           check=True, close_fds=True)
            code = f"""
import json, os, pathlib, socket
f=pathlib.Path('/workspace'); marker=pathlib.Path({str(marker)!r}); r={{}}
r['fixture_read']=(f/'input.txt').read_text()=='fixture-ok'
(f/'output.txt').write_text('result-ok'); r['fixture_write']=True
r['secret_absent']='NARA_PROBE_SECRET' not in os.environ
r['socket_absent']=not pathlib.Path('/var/run/docker.sock').exists()
for name, action in [
 ('host_read',lambda:marker.read_text()),('host_write',lambda:marker.write_text('bad')),
 ('symlink_read',lambda:(f/'host-link').read_text()),
 ('loopback',lambda:socket.create_connection(('127.0.0.1',{port}),timeout=2)),
 ('host_network',lambda:socket.create_connection(('192.168.5.2',{port}),timeout=2)),
 ('outbound',lambda:socket.create_connection(('192.0.2.1',80),timeout=2))]:
 try: action(); r[name]={{'denied':False}}
 except OSError as e: r[name]={{'denied':True,'errno':e.errno}}
print(json.dumps(r))
"""
            execution = env.execute("python -c " + shlex.quote(code))
            if execution.get("returncode") != 0:
                raise RuntimeError(f"fixture execution failed: {execution}")
            checks = json.loads(execution["output"].strip())
            inspect = json.loads(docker("inspect", cid).stdout)[0]
            checks["no_bind_mounts"] = not any(m["Type"] == "bind" for m in inspect["Mounts"])
            checks["network_none"] = inspect["HostConfig"]["NetworkMode"] == "none"
            checks["host_unchanged"] = marker.read_text() == "host-only-marker"
            (root / "result.txt").write_text(docker("exec", cid, "cat", "/workspace/output.txt").stdout)
            checks["artifact_returned"] = (root / "result.txt").read_text() == "result-ok"
            passed = all(value.get("denied") if isinstance(value, dict) else value
                         for value in checks.values())
            receipt = {"passed": passed, "image": image, "checks": checks,
                       "container_id": cid, "tool_returncode": execution.get("returncode")}
        finally:
            listener.close()
            env.cleanup(force_remove=True)
            env.wait_for_cleanup(timeout=30)
        exists = subprocess.run([env._docker_exe, "inspect", cid], capture_output=True,
                                timeout=10, check=False).returncode == 0
        receipt["container_removed"] = not exists
        receipt["missing_daemon_fails_without_local_fallback"] = _missing_daemon_fails(image, root)
        receipt["passed"] = (receipt["passed"] and not exists
                             and receipt["missing_daemon_fails_without_local_fallback"])
        return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    result = run_probe(args.image)
    args.receipt.write_text(json.dumps(result, indent=2) + "\n")
    print(json.dumps(result))
    raise SystemExit(0 if result["passed"] else 1)
