"""Supervise a memory-scoped AIAgent whose only executable tool lives in Docker."""

import hashlib
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tempfile
import time


class CleanupUnconfirmed(RuntimeError):
    """The supervisor cannot prove that its container was removed."""


class ScopedWorkerFailed(RuntimeError):
    """A child exited after recording a bounded, non-sensitive failure kind."""

    def __init__(self, kind):
        self.kind = kind
        super().__init__('Scoped terminal worker failed')


FAILURE_KINDS = frozenset({'timeout', 'connection', 'rate_limit', 'authentication',
                           'provider_rejected', 'container_command', 'worker_failed'})


def _failure_kind(path, task):
    try:
        if path.stat().st_size > 256:
            return 'worker_failed'
        record = json.loads(path.read_text(encoding='utf-8-sig'))
        if record.get('task_id') == task and record.get('kind') in FAILURE_KINDS:
            return record['kind']
    except (OSError, UnicodeError, ValueError, TypeError, AttributeError):
        pass
    return 'worker_failed'


def validate_terminal(settings):
    from nara_platform.host.facts import os_family

    if not isinstance(settings, dict) or set(settings) != {"image", "docker_host"}:
        raise ValueError("Scoped terminal requires image and docker_host")
    if not isinstance(settings["image"], str) or not re.fullmatch(r"[A-Za-z0-9._/:-]+@sha256:[0-9a-f]{64}", settings["image"]):
        raise ValueError("Scoped terminal requires a digest-pinned Docker image")
    endpoint = settings["docker_host"]
    if not isinstance(endpoint, str) or not endpoint.startswith("unix:///") or any(c in endpoint for c in "\n\r\0?#"):
        raise ValueError("Scoped terminal requires an explicit local Unix Docker endpoint")
    if os_family() not in {"darwin", "linux"}:
        raise ValueError("Scoped terminal currently requires a Unix host")


def _environment(home, settings, executable):
    from nara_cli._startup_fast import project_root_str
    from tools.environments.local import served_profile_child_env

    root = project_root_str()
    sites = [str(Path(p).resolve()) for p in sys.path if p and Path(p).name == "site-packages"]
    base = {"HOME": str(home), "PATH": os.pathsep.join([str(Path(executable).parent), os.defpath]),
            "DOCKER_HOST": settings["docker_host"], "DOCKER_CONFIG": str(home / "docker-config"),
            "PYTHONPATH": os.pathsep.join([str(root), *sites]), "PYTHONDONTWRITEBYTECODE": "1"}
    return served_profile_child_env(base, target_home=home / "profile", inherit_credentials=False)


def _cleanup(executable, env, task):
    # Labels are minted before spawn and never supplied by the model. An ID file
    # alone would miss the window between daemon create and supervisor receipt.
    deadline = time.monotonic() + 10
    select = [executable, "ps", "-aq", "--filter", "label=nara-agent=1", "--filter", "label=nara-task-id=" + task]
    def remaining():
        budget = deadline - time.monotonic()
        if budget <= 0:
            raise TimeoutError("Scoped terminal cleanup deadline exceeded")
        return budget
    ids = subprocess.check_output(select, env=env, timeout=remaining()).split()
    if ids:
        subprocess.run([executable, "rm", "-f", *ids], env=env, capture_output=True, check=True, timeout=remaining())
        if subprocess.check_output(select, env=env, timeout=remaining()).strip():
            raise RuntimeError("Scoped terminal container remains")


def _worker_result(target, task):
    if target.stat().st_size > 65536:
        raise ValueError('Scoped terminal result exceeds limit')
    result = json.loads(target.read_text(encoding='utf-8-sig'))
    if not isinstance(result, dict) or result.get('task_id') != task:
        raise ValueError('Scoped terminal worker result identity mismatch')
    return result


def _seal_candidate(home, request, executable, env, active, seal):
    from tools.delegate_workspace_seal import seal_outbox
    result = _worker_result(home / 'candidate.json', request['task_id'])
    manifest = seal_outbox(executable, env, request, result, active)
    active()
    seal(manifest, result)
    # The SQLite transaction above must commit before cleanup is acknowledged.
    (home / 'sealed.ack').write_bytes(b'sealed')


def _supervise(home, request, settings, broker, grant, seal=None):
    from tools.environments.docker import find_docker

    executable = find_docker()
    if not executable:
        raise RuntimeError("Scoped terminal Docker executable unavailable")
    env = _environment(home, settings, executable)
    task = request["task_id"]
    path = Path(__file__).with_name("delegate_scoped_terminal_worker.py")
    encoded = json.dumps(request).encode()
    read_fd, owner_fd = os.pipe()
    with (home / "worker.stdout").open("wb") as out, (home / "worker.stderr").open("wb") as err:
        try:
            proc = subprocess.Popen([sys.executable, str(path), str(read_fd)], cwd=home, env=env, stdin=subprocess.PIPE,
                                    stdout=out, stderr=err, pass_fds=(read_fd,),
                                    start_new_session=True)  # detached-spawn: ok — expiry and owner-pipe EOF end this owned group
        except BaseException:
            os.close(owner_fd)
            raise
        finally:
            os.close(read_fd)
        try:
            pending = encoded
            sealed = False
            while True:
                broker.require_active(grant)
                try:
                    proc.communicate(pending, timeout=min(0.25, max(0.01, grant.expires - time.monotonic())))
                    break
                except subprocess.TimeoutExpired:
                    pending = None
                    if seal is not None and not sealed and (home / 'candidate.json').exists():
                        _seal_candidate(home, request, executable, env, lambda: broker.require_active(grant), seal)
                        sealed = True
            broker.require_active(grant)
            if proc.returncode:
                raise ScopedWorkerFailed(_failure_kind(home / 'failure.json', task))
            if seal is not None and not sealed:
                raise RuntimeError('Scoped workspace exited without a host-sealed outbox')
            return _worker_result(home / 'result.json', task)
        finally:
            try:
                try:
                    if proc.poll() is None:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)  # windows-footgun: ok — Unix-only Docker worker validated before spawn
                        except ProcessLookupError:
                            pass  # the owned group exited between poll and kill
                        proc.wait(timeout=2)
                finally:
                    _cleanup(executable, env, task)
            except (OSError, RuntimeError, subprocess.SubprocessError) as exc:
                raise CleanupUnconfirmed("Scoped terminal cleanup unconfirmed") from exc
            finally:
                os.close(owner_fd)


def run_terminal_worker(broker, grant, model, steps, settings, port, *, instructions="",
                        workspace=None, budgets=None, toolsets=None, seal=None, model_connection=None):
    backend = 'ollama-cloud-workspace' if model_connection is not None else 'ollama-local-terminal'
    result = {"worker_id": grant.worker_id, "route": {"backend": backend}, "model": model,
              "api_calls": 0, "cost_status": "unknown", "answer_verified": False, "read_evidence": {},
              "context_delivery": "container_snapshot", "provided_memory_ids": []}
    try:
        validate_terminal(settings)
        records = []
        for memory_id in sorted(grant.memory_ids):
            item = broker.read(grant, memory_id)
            if "content" not in item:
                raise ValueError("Granted record unavailable")
            records.append(item)
            result["read_evidence"][memory_id] = hashlib.sha256(item["content"].encode()).hexdigest()
        result["provided_memory_ids"] = sorted(grant.memory_ids)
        request = {"task_id": "scoped-" + grant.worker_id, "goal": grant.mission, "records": records,
                   "instructions": instructions,
                   "model": model, "steps": steps, "image": settings["image"], "port": port}
        if workspace is not None:
            if seal is None:
                raise ValueError('Workspace execution requires durable host sealing')
            request.update(workspace=workspace, budgets=budgets, toolsets=toolsets)
            if model_connection is not None:
                request['model_connection'] = model_connection
        result.update(api_calls=None, inference_status="unknown")
        with tempfile.TemporaryDirectory(prefix="nara-scoped-terminal-") as directory:
            extra = {'seal': lambda manifest, candidate: seal(manifest, {**result, **candidate})} if seal is not None else {}
            observed = _supervise(Path(directory), request, settings, broker, grant, **extra)
        return {**result, **observed, **({'cleanup_status': 'confirmed'} if workspace is not None else {})}
    except CleanupUnconfirmed:
        return {**result, "status": "indeterminate", "cleanup_status": "unknown",
                "error": "Scoped terminal cleanup unconfirmed"}
    except ScopedWorkerFailed as exc:
        return {**result, "status": "error", "error": "Scoped terminal worker did not complete",
                "failure_kind": exc.kind}
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, subprocess.SubprocessError):
        # No prompt, memory, process output or host path in a failed result.
        return {**result, "status": "error", "error": "Scoped terminal worker did not complete"}
    finally:
        broker.revoke(grant)
