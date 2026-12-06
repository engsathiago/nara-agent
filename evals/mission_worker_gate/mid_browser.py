"""Crash a managed Kanban worker after one real browser POST, then resume it."""

from __future__ import annotations

import asyncio
from contextlib import suppress
import json
import os
from pathlib import Path
import signal
import sys
import threading
import time

from evals.computer_control_gate.run_gate import _server, _state
from evals.mission_gateway_turn_gate.run import _model_server
from evals.mission_worker_gate.run import (
    PROFILE, _call, _chat, _isolated_profile, _kill_at_checkpoint, _owner,
    _require, _run_restart,
)


OBJECTIVE = 'Submit one owned browser form and verify its destination state'
CRITERION = 'The owned server records exactly one submission'
RECOVERY_METHOD = 'independent browser destination observation'


def _url() -> str:
    return os.environ['NARA_BROWSER_GATE_URL']


def _post_code(url: str) -> str:
    return (f'new_tab({url!r})\nwait_for_load()\n'
            'js("document.querySelector(\'#commit\').click()")\n'
            'wait_for_load()\nprint(js("document.body.innerText"))')


def _read_code(url: str) -> str:
    return f'new_tab({(url + "state")!r})\nwait_for_load()\nprint(js("document.body.innerText"))'


def _reply(request):
    messages = request.get('messages') or []
    user_index = max((i for i, msg in enumerate(messages) if msg['role'] == 'user'), default=-1)
    prompt = str(messages[user_index]['content']) if user_index >= 0 else ''
    if not request.get('tools') and "Agent's most recent response:" in prompt:
        return {'role': 'assistant', 'content': json.dumps({'verdict': 'done', 'reason': 'Fixture task completed.'})}
    results = [msg for msg in messages[user_index + 1:] if msg['role'] == 'tool']
    if 'Start the browser mission' in prompt and not results:
        return _call(request, 'nara_mission_start', {'objective': OBJECTIVE, 'completion_criteria': [CRITERION]})
    if 'Add the browser task' in prompt and not results:
        return _call(request, 'nara_mission_task_add', {
            'title': 'Submit owned form', 'assignee': PROFILE,
            'body': f'Open {_url()} with browser_exec, submit the form once, then verify /state and complete the card.',
        })
    if 'work kanban task ' in prompt:
        recovered = 'Recovered browser_exec receipt:' in prompt
        if not results:
            code = _read_code(_url()) if recovered else _post_code(_url())
            return _call(request, 'browser_exec', {'code': code, 'session': 'nara-kanban-browser', 'timeout_s': 90})
        if len(results) == 1:
            raw = str(results[0]['content'])
            start = raw.find('{"success"')
            _require(start >= 0, f'browser tool returned no result: {raw[:300]}')
            observed, _ = json.JSONDecoder().raw_decode(raw[start:])
            _require(observed.get('success') is True, f'browser tool failed: {observed}')
            expected = '"submissions": 1' if recovered else 'nara-owned-commit:1'
            _require(expected in str(observed.get('output')), f'browser did not observe {expected}: {observed}')
            return _call(request, 'kanban_complete', {'summary': 'Submitted once and verified destination.'})
    return {'role': 'assistant', 'content': 'Browser gate step finished.'}


def _recorded_reply(output: Path):
    def reply(request):
        try:
            return _reply(request)
        except ValueError as exc:
            _publish(output / 'model-reply-error.json', {
                'error': str(exc),
                'offered_tools': sorted(tool['function']['name'] for tool in request.get('tools', [])),
                'last_role': (request.get('messages') or [{}])[-1].get('role'),
            })
            raise
    return reply


def _publish(path: Path, payload: dict) -> None:
    pending = path.with_suffix('.pending')
    pending.write_text(json.dumps(payload), encoding='utf-8')
    pending.replace(path)


def _await(predicate, timeout: float, message: str):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if result := predicate():
            return result
        threading.Event().wait(0.1)
    raise RuntimeError(message)


def arm_browser_crash(output: Path) -> None:
    seam = output / 'browser-crash-seam'
    seam.mkdir()
    (seam / 'sitecustomize.py').write_text(
        'import sys\n'
        'if sys.orig_argv[1:3] == ["-m", "agent.managed_worker"]:\n'
        '    from evals.mission_worker_gate.mid_browser import intercept_browser_settlement\n'
        f'    intercept_browser_settlement({str(output)!r})\n', encoding='utf-8')
    os.environ['PYTHONPATH'] = os.pathsep.join((str(seam), os.environ['PYTHONPATH']))


def intercept_browser_settlement(output: str) -> None:
    from plugins.mission_control import effect_hooks

    settle = effect_hooks.post_tool_call

    def stop_after_browser(**kwargs):
        if kwargs.get('tool_name') == 'browser_exec' and kwargs.get('status') == 'ok':
            result = json.loads(kwargs['result'])
            if result.get('success') and 'nara-owned-commit:1' in str(result.get('output')):
                _publish(Path(output) / 'browser-returned.json', {
                    'worker_pid': os.getpid(), 'tool_call_id': kwargs.get('tool_call_id'),
                    'browser_result': result.get('output'),
                })
                os.kill(os.getpid(), signal.SIGSTOP)
        return settle(**kwargs)

    effect_hooks.post_tool_call = stop_after_browser


def _checkpoint(conn, output: Path, store, mission_id: str, task_id: str,
                chat_session: str, owner_pid: int, instance_id: str) -> None:
    from nara_cli import kanban_db as kb
    from nara_cli.kanban_db_dispatch import dispatch_once

    tick = dispatch_once(conn, max_spawn=1)
    _require(len(tick.spawned) == 1 and tick.spawned[0][0] == task_id,
             f'dispatch did not spawn the browser task: {tick}')
    witness_path = output / 'browser-returned.json'
    witness = _await(lambda: witness_path if witness_path.exists() else None, 120,
                     'managed worker did not submit the browser form')
    returned = json.loads(witness.read_text(encoding='utf-8'))
    events = kb.list_events(conn, task_id)
    spawned, = [event for event in events if event.kind == 'spawned']
    bound, = [event for event in events if event.kind == 'worker_bound']
    admitted, = [event for event in events if event.kind == 'owner_admitted']
    _require(bound.payload['pid'] == returned['worker_pid'] and admitted.payload['pid'] == owner_pid,
             'browser worker identity disagreed with canonical Kanban events')
    mission = store.get(mission_id)
    receipt, = mission.receipts.values()
    _require(mission.status.value == 'running' and receipt['task_id'] == task_id
             and receipt['agent_id'] == admitted.payload['session_id']
             and receipt['tool'] == 'browser_exec' and receipt['effect_status'] == 'pending'
             and _state(_url()) == 1 and not any(event.kind == 'completed' for event in events),
             'browser POST did not leave one durable pending receipt')
    _publish(output / 'checkpoint.json', {
        **returned, 'mission_id': mission_id, 'task_id': task_id,
        'receipt_id': receipt['receipt_id'], 'run_id': spawned.run_id,
        'chat_session_id': chat_session, 'session_id': admitted.payload['session_id'],
        'owner_pid': owner_pid, 'gateway_instance_id': instance_id,
        'submitter_pid': spawned.payload['pid'], 'gate_pid': os.getpid(),
    })
    threading.Event().wait()


def _kill_detached(output: Path) -> None:
    checkpoint = output / 'checkpoint.json'
    witness = output / 'browser-returned.json'
    if checkpoint.exists():
        pids = json.loads(checkpoint.read_text(encoding='utf-8'))
        with suppress(ProcessLookupError):
            os.killpg(pids['submitter_pid'], signal.SIGKILL)
    elif witness.exists():
        pids = json.loads(witness.read_text(encoding='utf-8'))
    else:
        return
    with suppress(ProcessLookupError):
        os.killpg(pids['worker_pid'], signal.SIGKILL)


def exercise_browser(output: Path, home: Path) -> dict:
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.store import MissionStore

    with _model_server(_recorded_reply(output)) as (url, _requests):
        config = {
            '_config_version': DEFAULT_CONFIG['_config_version'],
            'gateway': {'standalone': True}, 'kanban': {'dispatch_in_gateway': False},
            'model': {'provider': 'custom', 'default': 'mission-browser-fixture',
                      'base_url': url, 'context_length': 65536},
            'browser': {'backend': 'browser-use', 'engine': 'auto',
                        'executable_path': os.environ['NARA_BROWSER_GATE_CHROMIUM']},
            'platform_toolsets': {'cli': ['mission_control', 'terminal', 'browser-use']},
            'auxiliary': {'title_generation': {'enabled': False}},
            'agent': {'api_max_retries': 1},
        }
        (home / 'config.yaml').write_text(json.dumps(config), encoding='utf-8')
        (home / 'models_dev_cache.json').write_text(json.dumps({'offline': {'id': 'offline', 'models': {}}}), encoding='utf-8')
        (home / '.env').write_text('OPENAI_API_KEY=loopback-only\n', encoding='utf-8')
        discover_plugins()
        arm_browser_crash(output)
        with _owner(home, output) as (owner_pid, endpoint):
            chat_session = asyncio.run(_chat(endpoint, home,
                ('Start the browser mission.', 'Add the browser task.')))
            store = MissionStore.open_default()
            mission, = store.list()
            _require(mission.goal_ref.get('session_id') == chat_session
                     and mission.completion_criteria == [CRITERION]
                     and len(mission.task_states) == 1, 'chat did not link one browser task')
            task_id, = mission.task_states
            with connect_closing() as conn:
                _checkpoint(conn, output, store, mission.mission_id, task_id,
                            chat_session, owner_pid, endpoint.instance_id)
    raise RuntimeError('browser gate ended without crash checkpoint')


def _browser_read(url: str, task_id: str) -> dict:
    from model_tools import handle_function_call

    raw = handle_function_call('browser_exec', {'code': _read_code(url),
        'session': 'nara-browser-recovery', 'timeout_s': 90},
        task_id=task_id, session_id='independent-recovery', tool_call_id='recovery-read')
    result = json.loads(raw) if isinstance(raw, str) else raw
    _require(isinstance(result, dict) and result.get('success') is True
             and '"submissions": 1' in str(result.get('output')),
             'restarted Nara browser did not observe one destination submission')
    return result


def _dispatch_retry(conn, task_id: str, old_run_id: int, owner_pid: int):
    from nara_cli import kanban_db as kb
    from nara_cli.kanban_db_dispatch import dispatch_once, reap_worker_zombies

    dispatch_once(conn, max_spawn=0)
    old = kb.get_run(conn, old_run_id)
    _require(old.outcome == 'crashed', f'old browser run was not reclaimed: {old.outcome}')
    tick = dispatch_once(conn, max_spawn=1)
    _require(len(tick.spawned) == 1 and tick.spawned[0][0] == task_id,
             f'dispatch did not restart the browser task: {tick}')
    events = kb.list_events(conn, task_id)
    new_run, = [event.run_id for event in events if event.kind == 'spawned' and event.run_id != old_run_id]

    def terminal():
        rows = kb.list_events(conn, task_id)
        result = next((event for event in rows if event.kind == 'worker_result' and event.run_id == new_run), None)
        if result:
            return result, rows

    result, events = _await(terminal, 120, 'replacement browser worker did not finish')
    reap_worker_zombies()
    run = kb.get_run(conn, new_run)
    task = kb.get_task(conn, task_id)
    admitted, = [event for event in events if event.kind == 'owner_admitted' and event.run_id == new_run]
    bound, = [event for event in events if event.kind == 'worker_bound' and event.run_id == new_run]
    _require(result.payload['exit_code'] == 0 and run.outcome == 'completed' and task.status == 'done'
             and admitted.payload['pid'] == owner_pid and bound.payload['pid'] == result.payload['pid']
             and sum(event.kind == 'spawned' for event in events) == 2
             and sum(event.kind == 'completed' for event in events) == 1,
             'replacement browser worker did not complete the same card exactly once')
    return run, admitted.payload['session_id']


def resume_browser(output: Path, home: Path) -> dict:
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.kanban_db_dispatch import dispatch_once
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.contracts import EffectStatus, Verification, VerificationStatus
    from plugins.mission_control.receipts import ReceiptStore
    from plugins.mission_control.store import MissionStore
    from plugins.mission_control.verification import VerificationService

    discover_plugins()
    checkpoint = json.loads((output / 'checkpoint.json').read_text(encoding='utf-8'))
    mission_id, task_id, receipt_id = (checkpoint[key] for key in ('mission_id', 'task_id', 'receipt_id'))
    store = MissionStore.open_default()
    _require(store.get(mission_id).receipts[receipt_id]['effect_status'] == 'pending'
             and _state(_url()) == 1, 'restart did not preserve the unresolved browser effect')
    with _model_server(_recorded_reply(output)) as (url, _requests):
        config = home / 'config.yaml'
        payload = json.loads(config.read_text(encoding='utf-8'))
        payload['model']['base_url'] = url
        config.write_text(json.dumps(payload), encoding='utf-8')
        command = [sys.executable, '-c', 'from functools import partial; from gateway import run; '
                   'run._start_gateway_housekeeping = partial(run._start_gateway_housekeeping, interval=1); run.main()']
        with _owner(home, output, command=command, logfile='restarted-owner.log') as (owner_pid, endpoint):
            _require(owner_pid != checkpoint['owner_pid'] and endpoint.instance_id != checkpoint['gateway_instance_id'],
                     'gateway did not restart with a new owner and instance')
            _await(lambda: store.get(mission_id).status.value == 'needs_input', 20,
                   'gateway did not flag unresolved browser effect')
            with connect_closing() as conn:
                dispatch_once(conn, max_spawn=0)
                held = dispatch_once(conn, max_spawn=1)
                _require(not held.spawned and _state(_url()) == 1,
                         'Kanban retried the unresolved browser effect before observation')
            observed = _browser_read(_url(), task_id)
            _require(_state(_url()) == 1, 'independent destination count changed during recovery')
            ReceiptStore(store).settle(mission_id, receipt_id, EffectStatus.CONFIRMED,
                observed_result={'submissions': 1, 'browser_output': observed['output']},
                verification_method=RECOVERY_METHOD, verification_status=VerificationStatus.PASS,
                destination_operation_id='owned-form:submission:1',
                idempotency_key='browser-gate:reconciled', actor_id='independent-recovery')
            store.transition(mission_id, 'running', idempotency_key='browser-gate:resume')
            with connect_closing() as conn:
                run, worker_session = _dispatch_retry(conn, task_id, checkpoint['run_id'], owner_pid)
            _require(_state(_url()) == 1, 'replacement worker submitted the form again')
            mission = store.get(mission_id)
            receipts = [row for row in mission.receipts.values() if row['task_id'] == task_id]
            _require(mission.task_states[task_id] == 'done' and len(receipts) == 4
                     and {row['tool'] for row in receipts} == {'browser_exec', 'kanban_complete'}
                     and sum(row['tool'] == 'browser_exec' for row in receipts) == 3
                     and all(row['effect_status'] == 'confirmed' for row in receipts),
                     'browser recovery did not retain exact effect history')
            evidence = output / 'browser-observation.json'
            evidence.write_text(json.dumps({'submissions': _state(_url()),
                'recovered_receipt_id': receipt_id, 'worker_session_id': worker_session,
                'browser_output': observed['output']}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            artifacts = ArtifactStore.open_default()
            artifact = artifacts.put_file(mission_id, evidence, producer_id='independent-recovery',
                                          media_type='application/json')
            verifier = VerificationService(store, artifacts)
            verification = verifier.record(Verification(
                verification_id='browser-gate:verified', mission_id=mission_id, criterion=CRITERION,
                verifier_id='browser-gate-verifier', executor_id=worker_session,
                status=VerificationStatus.PASS, evidence_artifact_ids=[artifact.artifact_id],
                method='destination counter plus restarted Nara browser',
                explanation='One POST persisted; replacement worker read state and did not resubmit.'))
            _require(not verifier.blockers(mission_id), 'independent browser verification blocked completion')
            store.transition(mission_id, 'verifying', idempotency_key='browser-gate:verifying')
            store.transition(mission_id, 'completed', idempotency_key='browser-gate:completed')
            _require(store.verify_projection(mission_id), 'mission projection diverged after browser recovery')
            return {'status': 'passed', 'crash_point': 'after_browser_post_before_receipt_settlement',
                    'crash_signal': 'SIGKILL', 'mission_id': mission_id, 'task_id': task_id,
                    'mission_status': store.get(mission_id).status.value,
                    'crashed_run_id': checkpoint['run_id'], 'completed_run_id': run.id,
                    'worker_attempt_count': 2, 'independent_submissions': _state(_url()),
                    'dispatch_held_while_unresolved': True,
                    'reconciled_browser_receipt_id': receipt_id,
                    'artifact_id': artifact.artifact_id, 'verification_status': verification.status.value,
                    'original_owner_pid': checkpoint['owner_pid'], 'restarted_owner_pid': owner_pid}


def run_mid_browser_recovery(output: Path) -> dict:
    import pm
    from nara_cli.gateway_runtime import _owner_pid

    if os.environ.get('NARA_BROWSER_GATE_CHROMIUM'):
        chromium = Path(os.environ['NARA_BROWSER_GATE_CHROMIUM'])
    else:
        installed = pm.installed_package('chromium')
        chromium = installed.binary if installed is not None else None
    _require(chromium is not None and chromium.is_file(),
             'Nara Chromium is required for the browser recovery gate')
    output = output.resolve()
    env = _isolated_profile(output)
    env.update({'NARA_BROWSER_GATE_CHROMIUM': str(chromium),
                'NARA_KANBAN_CRASH_GRACE_SECONDS': '0'})
    state = {'submissions': 0}
    server = _server(state)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    env['NARA_BROWSER_GATE_URL'] = f'http://127.0.0.1:{server.server_address[1]}/'
    try:
        _kill_at_checkpoint(output, env, '--mid-browser-child-output', kill_detached=_kill_detached)
        result = _run_restart(output, env, '--mid-browser-resume-output')
        _require(result['independent_submissions'] == state['submissions'] == 1,
                 'outer server observed a different submission count')
        return result
    finally:
        server.shutdown()
        server.server_close()
        # A Kanban completion notification may cold-start a profile gateway
        # after the explicit owner exits. Its authenticated pid record is scoped
        # to this one disposable profile, so close that process group too.
        owner = _owner_pid(output / 'state' / 'profiles' / PROFILE)
        if owner is not None:
            with suppress(ProcessLookupError):
                group = os.getpgid(owner)
                if group != os.getpgrp():
                    os.killpg(group, signal.SIGTERM)
