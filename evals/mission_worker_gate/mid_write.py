"""Crash a canonical Kanban worker after its file tool returns, then resume."""

from __future__ import annotations

from contextlib import suppress
import hashlib
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time

from evals.mission_worker_gate.run import (
    CONTENT, _call, _dispatch, _isolated_profile, _kill_at_checkpoint, _model_server,
    _owner, _reply, _require, _run_restart, _verify, _worker_admission,
)


def _publish(path, payload):
    pending = path.with_suffix('.pending')
    pending.write_text(json.dumps(payload), encoding='utf-8')
    pending.replace(path)


def _await(predicate, timeout, error):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        threading.Event().wait(0.1)
    raise RuntimeError(error)


def _file_identity(path):
    st = path.stat()
    return [st.st_dev, st.st_ino, st.st_mtime_ns, st.st_ctime_ns]


def arm_write_crash(output):
    """Install a Python startup hook for the first managed worker only."""
    seam = output / 'crash-seam'
    seam.mkdir()
    (seam / 'sitecustomize.py').write_text(
        'import sys\n'
        'if sys.orig_argv[1:3] == ["-m", "agent.managed_worker"]:\n'
        '    from evals.mission_worker_gate.mid_write import intercept_write_settlement\n'
        f'    intercept_write_settlement({str(output)!r})\n', encoding='utf-8')
    os.environ['PYTHONPATH'] = os.pathsep.join((str(seam), os.environ['PYTHONPATH']))


def intercept_write_settlement(output):
    from plugins.mission_control import effect_hooks

    settle = effect_hooks.post_tool_call

    def stop_after_write(**kwargs):
        if kwargs.get('tool_name') == 'write_file' and kwargs.get('status') == 'ok':
            result = json.loads(kwargs['result'])
            path = Path(result['resolved_path'])
            _publish(Path(output) / 'write-returned.json', {
                'worker_pid': os.getpid(), 'path': str(path), 'identity': _file_identity(path),
                'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
            })
            # Stop the interpreter even if the caller has a callback timeout.
            os.kill(os.getpid(), signal.SIGSTOP)
        return settle(**kwargs)

    effect_hooks.post_tool_call = stop_after_write


def checkpoint_write(conn, output, store, mission_id, task_id, chat_session, owner_pid, instance_id):
    from nara_cli import kanban_db as kb
    from nara_cli.kanban_db_dispatch import dispatch_once

    tick = dispatch_once(conn, max_spawn=1)
    _require(len(tick.spawned) == 1 and tick.spawned[0][0] == task_id,
             f'dispatch did not spawn the chat task: {tick}')
    witness = output / 'write-returned.json'
    _await(witness.exists, 60, 'managed worker did not return from write_file')
    written = json.loads(witness.read_text(encoding='utf-8'))
    events = kb.list_events(conn, task_id)
    spawned, = [event for event in events if event.kind == 'spawned']
    bound, = [event for event in events if event.kind == 'worker_bound']
    admitted, = [event for event in events if event.kind == 'owner_admitted']
    _require(bound.payload['pid'] == written['worker_pid'] and admitted.payload['pid'] == owner_pid
             and len({owner_pid, spawned.payload['pid'], written['worker_pid'], os.getpid()}) == 4,
             'the process that wrote the file was not the managed worker')
    mission = store.get(mission_id)
    receipt, = mission.receipts.values()
    _require(mission.status.value == 'running' and receipt['task_id'] == task_id
             and receipt['agent_id'] == admitted.payload['session_id'] and receipt['tool'] == 'write_file'
             and receipt['effect_status'] == 'pending'
             and receipt['expected_effect']['sha256'] == written['sha256']
             and receipt['expected_effect']['path'] == written['path']
             and Path(written['path']).read_bytes() == CONTENT.encode('utf-8')
             and not any(event.kind in {'completed', 'worker_result'} for event in events),
             'missing durable pending write or destination evidence at the crash point')
    _publish(output / 'checkpoint.json', {
        **written, 'mission_id': mission_id, 'task_id': task_id, 'run_id': spawned.run_id,
        'receipt_id': receipt['receipt_id'], 'owner_pid': owner_pid, 'gateway_instance_id': instance_id,
        'chat_session_id': chat_session, 'session_id': admitted.payload['session_id'],
        'submitter_pid': spawned.payload['pid'], 'gate_pid': os.getpid(),
    })
    threading.Event().wait()


def _kill_detached(output):
    checkpoint = output / 'checkpoint.json'
    witness = output / 'write-returned.json'
    if checkpoint.exists():
        pids = json.loads(checkpoint.read_text(encoding='utf-8'))
        # Kill the submitter and worker, both started in their own sessions. The
        # gate process group kill separately covers the profile owner.
        with suppress(ProcessLookupError):
            os.killpg(pids['submitter_pid'], signal.SIGKILL)
    elif witness.exists():
        pids = json.loads(witness.read_text(encoding='utf-8'))
    else:
        return
    with suppress(ProcessLookupError):
        os.killpg(pids['worker_pid'], signal.SIGKILL)


def _reply_after_restart(request, identities):
    messages = request.get('messages', [])
    user = max((i for i, msg in enumerate(messages) if msg['role'] == 'user'), default=-1)
    prompt = str(messages[user]['content'])
    for line in prompt.splitlines():
        prefix = 'Recovered write_file destination: '
        if line.startswith(prefix):
            path = json.loads(line.removeprefix(prefix))
            results = [msg for msg in messages[user + 1:] if msg['role'] == 'tool']
            if not results:
                return _call(request, 'read_file', {'path': path, 'limit': len(CONTENT.splitlines())})
            if len(results) == 1:
                identities.append(_file_identity(Path(path)))
                return _call(request, 'kanban_complete', {'summary': 'Wrote the report.', 'artifacts': [path]})
            return {'role': 'assistant', 'content': 'Report gate step finished.'}
    # A worker without recovery context follows the original recipe and
    # attempts the overwrite. End that retry promptly so the assertion is clear.
    if request.get('tools') and 'work kanban task ' in prompt and any(
        msg['role'] == 'tool' for msg in messages[user + 1:]
    ):
        return _call(request, 'kanban_block', {'reason': 'Retry did not receive the recovered write receipt.'})
    return _reply(request)


def _resume_dispatch(output, home, checkpoint, store):
    from nara_cli import kanban_db as kb
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.kanban_db_dispatch import dispatch_once

    mission_id, task_id, receipt_id = (checkpoint[key] for key in ('mission_id', 'task_id', 'receipt_id'))
    identities = []
    with _model_server(lambda request: _reply_after_restart(request, identities)) as (url, _requests):
        config = home / 'config.yaml'
        payload = json.loads(config.read_text(encoding='utf-8'))
        payload['model']['base_url'] = url
        config.write_text(json.dumps(payload), encoding='utf-8')
        # Run the gateway's real housekeeping sweep with an abbreviated tick.
        command = [sys.executable, '-c', 'from functools import partial; from gateway import run; '
                   'run._start_gateway_housekeeping = partial(run._start_gateway_housekeeping, interval=1); run.main()']
        with _owner(home, output, command=command, logfile='restarted-owner.log') as (owner_pid, endpoint):
            _require(owner_pid != checkpoint['owner_pid'] and endpoint.instance_id != checkpoint['gateway_instance_id'],
                     'the profile owner and runtime instance were not restarted')
            def observed():
                receipt = store.get(mission_id).receipts[receipt_id]
                if receipt['effect_status'] == 'confirmed':
                    return receipt['observed_result']

            observation = _await(observed, 20, 'the restarted gateway did not reconcile the pending receipt')
            _require(observation.get('evidence_reference') == f"sha256:{checkpoint['sha256']}",
                     'the original receipt was not independently observed')
            with connect_closing() as conn:
                # A zero-spawn tick runs the canonical crash sweep before the retry.
                dispatch_once(conn, max_spawn=0)
                prior = kb.get_run(conn, checkpoint['run_id'])
                _require(prior.outcome == 'crashed', f'old claim was not reclaimed as crashed: {prior.outcome}')
                owner, worker, submitter_pid, run, attachment = _dispatch(
                    conn, task_id, owner_pid, prior_run=prior.id)
                events = kb.list_events(conn, task_id)
            _require(sum(event.kind == 'spawned' for event in events) == 2
                     and sum(event.kind == 'completed' for event in events) == 1
                     and len({checkpoint['worker_pid'], worker['pid']}) == 2
                     and checkpoint['submitter_pid'] != submitter_pid
                     and owner['session_id'] != checkpoint['session_id'],
                     'canonical recovery did not use exactly one new attempt')
            _require(identities == [checkpoint['identity']], 'the destination changed before completion')
            _worker_admission(home, owner, checkpoint['chat_session_id'])
            return owner, run, attachment, endpoint.instance_id


def resume_write(output, home):
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.store import MissionStore

    discover_plugins()
    checkpoint = json.loads((output / 'checkpoint.json').read_text(encoding='utf-8'))
    mission_id, task_id, receipt_id = (checkpoint[key] for key in ('mission_id', 'task_id', 'receipt_id'))
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    _require(mission.receipts[receipt_id]['effect_status'] == 'pending',
             'the original write receipt settled before restart')
    owner, run, attachment, instance_id = _resume_dispatch(output, home, checkpoint, store)
    mission = store.get(mission_id)
    receipts = [receipt for receipt in mission.receipts.values() if receipt['task_id'] == task_id]
    _require(mission.task_states[task_id] == 'done' and len(receipts) == 3
             and {receipt['tool'] for receipt in receipts} == {'write_file', 'read_file', 'kanban_complete'},
             'worker did not complete the task without duplicating the write')
    artifact_id, verification, read_receipt_id = _verify(
        store, mission_id, task_id, attachment, owner['session_id'], reconciled_write=receipt_id)
    events = store.events(mission_id)
    _require(all(sum(event.event_type == kind for event in events) == 3
                 for kind in ('mission.receipt_prepared', 'mission.receipt_settled')),
             'mission journal contains duplicate effect events')
    return {
        'status': 'passed', 'crash_point': 'after_write_file_before_receipt_settlement',
        'crash_signal': 'SIGKILL', 'mission_id': mission_id,
        'mission_status': store.get(mission_id).status.value, 'task_id': task_id,
        'original_owner_pid': checkpoint['owner_pid'], 'restarted_owner_pid': owner['pid'],
        'original_gateway_instance_id': checkpoint['gateway_instance_id'],
        'restarted_gateway_instance_id': instance_id, 'crashed_worker_pid': checkpoint['worker_pid'],
        'crashed_run_id': checkpoint['run_id'], 'completed_run_id': run.id, 'run_outcome': run.outcome,
        'worker_attempt_count': 2, 'confirmed_effect_count': len(receipts),
        'write_effect_count': 1, 'reconciled_write_receipt_id': receipt_id,
        'report_sha256': checkpoint['sha256'], 'artifact_id': artifact_id,
        'read_effect_receipt_id': read_receipt_id, 'verification_status': verification.status.value,
    }


def run_mid_write_recovery(output):
    output = output.resolve()
    env = _isolated_profile(output)
    env['NARA_KANBAN_CRASH_GRACE_SECONDS'] = '0'
    _kill_at_checkpoint(output, env, '--mid-write-child-output', kill_detached=_kill_detached)
    return _run_restart(output, env, '--mid-write-resume-output')
