"""Run chat → Mission Control → Kanban → managed worker → verified artifact locally."""

from __future__ import annotations

import argparse
import asyncio
from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time

from evals.mission_gateway_turn_gate.run import _model_server
from evals.mission_surface_gate.run import REPO

PROFILE = 'reporter'
MODEL = 'mission-worker-fixture'
OBJECTIVE = 'Produce one verified local report'
CRITERION = 'report.txt contains the expected report text'
FILENAME = 'report.txt'
CONTENT = 'Local mission report.\n' + 'Sustainability report test row. Measured total: 17.\n' * 380
WORK = f'Write and read back {FILENAME} in the Kanban workspace, then declare it as a completion artifact.'


def _require(condition, message):
    if not condition:
        raise RuntimeError(message)


def _call(request, name, arguments):
    available = {tool['function']['name'] for tool in request.get('tools', [])}
    if name not in available and 'tool_call' in available:
        name, arguments = 'tool_call', {'calls': [{'name': name, 'arguments': arguments}]}
    if name not in available:
        raise ValueError(f'model was not offered {name}')
    return {'role': 'assistant', 'content': None, 'tool_calls': [{
        'id': f'gate-{len(request["messages"])}-{name}', 'type': 'function',
        'function': {'name': name, 'arguments': json.dumps(arguments)},
    }]}


def _reply(request):
    messages = request.get('messages') or []
    if not messages:
        return {'role': 'assistant', 'content': ''}
    user_index = max((index for index, message in enumerate(messages) if message['role'] == 'user'), default=-1)
    prompt = str(messages[user_index]['content'])
    if not request.get('tools') and "Agent's most recent response:" in prompt:
        verdict = 'done' if 'Wrote the report.' in prompt else 'blocked'
        return {'role': 'assistant', 'content': json.dumps({'verdict': verdict, 'reason': 'Fixture goal response.'})}
    results = [entry for entry in messages[user_index + 1:] if entry['role'] == 'tool']
    if 'Start the report mission' in prompt and not results:
        return _call(request, 'nara_mission_start', {'objective': OBJECTIVE, 'completion_criteria': [CRITERION]})
    if 'Add the report task' in prompt and not results:
        return _call(request, 'nara_mission_task_add', {'title': 'Write report', 'assignee': PROFILE, 'body': WORK})
    if 'work kanban task ' in prompt:
        if not results:
            return _call(request, 'write_file', {'path': FILENAME, 'content': CONTENT})
        if len(results) == 1:
            written = json.loads(results[0]['content'])
            if not written.get('resolved_path') or written.get('error'):
                raise ValueError(f'write_file did not return a file: {written}')
            return _call(request, 'read_file', {'path': written['resolved_path'], 'limit': len(CONTENT.splitlines())})
        if len(results) == 2:
            written = json.loads(results[0]['content'])
            return _call(request, 'kanban_complete', {'summary': 'Wrote the report.', 'artifacts': [written['resolved_path']]})
    return {'role': 'assistant', 'content': 'Report gate step finished.'}


@contextmanager
def _owner(home, output):
    from nara_cli.gateway_runtime import discover_gateway_endpoint

    log_path = output / 'owner.log'
    with log_path.open('w', encoding='utf-8') as log:
        with subprocess.Popen(
            [sys.executable, '-m', 'gateway.run'], stdin=subprocess.DEVNULL,
            stdout=log, stderr=subprocess.STDOUT,
        ) as process:
            try:
                deadline = time.monotonic() + 40
                while process.poll() is None and time.monotonic() < deadline:
                    found = discover_gateway_endpoint(home)
                    if found.state == 'ready':
                        yield process.pid, found.endpoint
                        return
                    threading.Event().wait(0.1)
                raise RuntimeError(f'profile owner did not start: {log_path.read_text(encoding="utf-8")[-1500:]}')
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()


async def _chat(endpoint, home):
    from nara_cli.gateway_client import connect_gateway

    async with connect_gateway(endpoint) as client:
        session = await client.rpc('session.create', request_id='report-chat', source='cli', cwd=str(home))
        session_id = session['session_id']
        for index, text in enumerate(('Start the report mission.', 'Add the report task.'), 1):
            submitted = await client.rpc('prompt.submit', session_id=session_id, input_id=f'chat-{index}', text=text)
            _require(submitted['status'] == 'queued', f'chat turn {index} was not queued: {submitted}')
            async with asyncio.timeout(30):
                while True:
                    receipt = await client.rpc('prompt.receipt', session_id=session_id, admission_id=submitted['admission_id'])
                    if receipt['status'] in {'terminal', 'unknown'}:
                        break
                    await asyncio.sleep(0.1)
            _require(receipt['status'] == 'terminal', f'chat turn {index} did not settle: {receipt}')
        return session_id


def _dispatch(conn, task_id, owner_pid):
    from nara_cli import kanban_db as kb
    from nara_cli.kanban_db_dispatch import (
        _classify_worker_exit, _terminate_reclaimed_worker, _worker_log_exit_code, dispatch_once, reap_worker_zombies,
    )

    tick = dispatch_once(conn, max_spawn=1)
    _require(len(tick.spawned) == 1 and tick.spawned[0][0] == task_id, f'dispatch did not spawn the linked task: {tick}')
    spawned = [event for event in kb.list_events(conn, task_id) if event.kind == 'spawned']
    _require(len(spawned) == 1, 'dispatch did not retain one spawned process identity')
    submitter_pid = spawned[0].payload['pid']
    deadline = time.monotonic() + 60
    failure = None
    poll = threading.Event()
    while time.monotonic() < deadline:
        events = kb.list_events(conn, task_id)
        result = next((event for event in events if event.kind == 'worker_result'), None)
        if result and not kb._pid_alive(submitter_pid):
            break
        if not kb._pid_alive(submitter_pid):
            failure = 'dispatcher submitter exited before a worker result'
            break
        poll.wait(0.1)
    else:
        failure = 'worker did not finish before its deadline'
        active = kb.get_task(conn, task_id)
        if active.current_run_id == spawned[0].run_id:
            _terminate_reclaimed_worker(submitter_pid, active.claim_lock, started_at=spawned[0].payload['started_at'])
    reap_worker_zombies()
    log_path = kb.worker_logs_dir() / f'{task_id}.log'
    log = log_path.read_text(encoding='utf-8') if log_path.exists() else ''
    _require(failure is None, f'{failure}: {log[-2000:]}')

    evidence = {event.kind: event for event in events if event.run_id == result.run_id}
    for kind in ('claimed', 'owner_admitted', 'worker_bound', 'completed', 'worker_result'):
        _require(sum(event.run_id == result.run_id and event.kind == kind for event in events) == 1,
                 f'expected one {kind} event for the worker attempt: {log[-2000:]}')
    owner, worker = evidence['owner_admitted'].payload, evidence['worker_bound'].payload
    _require(owner['pid'] == owner_pid and len({owner_pid, submitter_pid, worker['pid'], os.getpid()}) == 4
             and result.payload['pid'] == worker['pid'] and result.payload['exit_code'] == 0
             and _worker_log_exit_code(task_id) == 0 and _classify_worker_exit(submitter_pid) == ('clean_exit', 0), 'process identity or exit evidence disagrees')
    task = kb.get_task(conn, task_id)
    run = kb.get_run(conn, result.run_id)
    _require(task.assignee == PROFILE and task.status == 'done' and run.outcome == 'completed'
             and run.id == spawned[0].run_id and run.worker_pid == submitter_pid,
             f'canonical task or attempt metadata disagrees: {task.status}/{run.outcome}')
    attachments = kb.list_attachments(conn, task_id)
    _require(len(attachments) == 1 and attachments[0].filename == FILENAME, 'worker did not preserve its report attachment')
    return owner, worker, submitter_pid, run, attachments[0]


def _verify(store, mission_id, task_id, attachment, worker_session):
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.contracts import Verification
    from plugins.mission_control.verification import VerificationService

    artifacts = ArtifactStore.open_default()
    mission = store.get(mission_id)
    receipts = {item['tool']: item for item in mission.receipts.values()
                if item['task_id'] == task_id and item['agent_id'] == worker_session}
    _require(all(receipts.get(tool, {}).get('effect_status') == 'confirmed'
                 for tool in ('write_file', 'read_file', 'kanban_complete')),
             f'mission did not observe confirmed worker tool receipts: {list(receipts)}')
    read_receipt = receipts['read_file']
    _require(len(read_receipt['artifact_ids']) == 1, 'report readback was not archived by the runtime')
    artifact_id, = read_receipt['artifact_ids']
    archived = artifacts.read_bytes(mission_id, artifact_id)
    digest = hashlib.sha256(archived).hexdigest()
    readback = json.loads(archived)
    report_rows = [line.partition('|')[2] for line in readback['content'].splitlines()]
    match = (digest == read_receipt['observed_result']['result_sha256']
             and not readback.get('truncated') and report_rows == CONTENT.splitlines()
             and Path(attachment.stored_path).read_bytes() == CONTENT.encode('utf-8'))
    verifier = VerificationService(store, artifacts)
    verification = verifier.record(Verification(
        verification_id='report-content', mission_id=mission_id, criterion=CRITERION,
        verifier_id='local-report-verifier', executor_id=worker_session,
        evidence_artifact_ids=[artifact_id], status='pass' if match else 'fail',
        method='exact-bytes-and-sha256', explanation='Compared the archived report to the expected UTF-8 bytes.',
    ))
    _require(match and not verifier.blockers(mission_id), 'independent report verification failed')
    store.transition(mission_id, 'verifying', idempotency_key='worker-gate:verifying')
    store.transition(mission_id, 'completed', idempotency_key='worker-gate:completed')
    _require(store.verify_projection(mission_id), 'mission projection is inconsistent with its event log')
    return artifact_id, verification, read_receipt['receipt_id']


def _worker_admission(home, owner, chat_session):
    import sqlite3
    from contextlib import closing

    path = home / 'state.db'
    _require(Path(owner['db']).resolve() == path.resolve() and owner['session_id'] != chat_session,
             'worker admission was not written by the assigned profile owner')
    with closing(sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)) as db:
        rows = db.execute('SELECT s.source, a.admission_id, a.status, a.outcome FROM session_admissions a '
                          'JOIN sessions s ON s.id = a.target_session_id WHERE a.target_session_id=? AND a.request_id=?',
                          (owner['session_id'], owner['request_id'])).fetchall()
    _require(len(rows) == 1 and rows[0][0] == 'kanban' and rows[0][2:] == ('terminal', 'completed'),
             f'expected one terminal Kanban admission receipt: {rows}')
    return rows[0][1]


def _exercise(output):
    from nara_cli.config_defaults import DEFAULT_CONFIG
    from nara_cli.kanban_db_connect import connect_closing
    from nara_cli.plugins import discover_plugins
    from plugins.mission_control.store import MissionStore

    home = Path(os.environ['NARA_HOME'])
    with _model_server(_reply) as (url, requests):
        config = {'_config_version': DEFAULT_CONFIG['_config_version'], 'gateway': {'standalone': True}, 'kanban': {'dispatch_in_gateway': False},
                  'model': {'provider': 'custom', 'default': MODEL, 'base_url': url, 'context_length': 65536},
                  'platform_toolsets': {'cli': ['mission_control', 'file']},
                  'auxiliary': {'title_generation': {'enabled': False}}, 'agent': {'api_max_retries': 1}}
        (home / 'config.yaml').write_text(json.dumps(config), encoding='utf-8')
        (home / 'models_dev_cache.json').write_text(json.dumps({'offline': {'id': 'offline', 'models': {}}}), encoding='utf-8')
        (home / '.env').write_text('OPENAI_API_KEY=loopback-only\n', encoding='utf-8')
        discover_plugins()
        with _owner(home, output) as (owner_pid, endpoint):
            chat_session = asyncio.run(_chat(endpoint, home))
            store = MissionStore.open_default()
            missions = store.list()
            _require(len(missions) == 1, 'chat did not create exactly one mission')
            mission = missions[0]
            _require(mission.goal_ref.get('session_id') == chat_session and mission.completion_criteria == [CRITERION]
                     and mission.status.value == 'running' and len(mission.task_states) == 1
                     and len(mission.task_requests) == 1, 'chat did not durably link one task to its running mission')
            task_id = next(iter(mission.task_states))
            with connect_closing() as conn:
                owner, worker, submitter_pid, run, attachment = _dispatch(conn, task_id, owner_pid)
            receipt = _worker_admission(home, owner, chat_session)
            current = store.get(mission.mission_id)
            _require(current.task_states[task_id] == 'done', 'mission did not observe canonical task completion')
            artifact_id, verification, read_receipt_id = _verify(
                store, mission.mission_id, task_id, attachment, owner['session_id'])
    return {'status': 'passed', 'model': MODEL, 'model_requests': len(requests), 'profile': PROFILE,
            'mission_id': mission.mission_id, 'mission_status': store.get(mission.mission_id).status.value,
            'chat_session_id': chat_session, 'task_id': task_id, 'run_id': run.id, 'run_outcome': run.outcome,
            'worker_session_id': owner['session_id'], 'owner_pid': owner_pid, 'submitter_pid': submitter_pid,
            'worker_pid': worker['pid'], 'worker_exit_code': 0, 'submitter_exit_code': 0,
            'worker_admission_id': receipt, 'worker_admission_status': 'terminal',
            'kanban_attachment_id': attachment.id, 'artifact_id': artifact_id, 'read_effect_receipt_id': read_receipt_id,
            'report_sha256': hashlib.sha256(CONTENT.encode('utf-8')).hexdigest(),
            'verification_status': verification.status.value, 'verification_id': verification.verification_id}


def run(output: Path) -> dict:
    """Run from a clean process with a fresh simulated account and profile."""
    output = output.resolve()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    user = output / 'user'
    user.mkdir(mode=0o700)
    profile = output / 'state' / 'profiles' / PROFILE
    profile.mkdir(mode=0o700, parents=True)
    (profile.parent.parent / 'config.yaml').write_text('{}\n', encoding='utf-8')
    env = {key: os.environ[key] for key in ('PATH', 'LANG', 'TZ', 'SYSTEMROOT', 'WINDIR', 'COMSPEC', 'TEMP', 'TMP',
                                           'PATHEXT', 'LOCALAPPDATA', 'APPDATA', 'PROGRAMDATA') if key in os.environ}
    env.update({'HOME': str(user), 'USERPROFILE': str(user), 'NARA_HOME': str(profile),
                'NARA_PROFILE': PROFILE, 'PYTHONPATH': str(REPO), 'NARA_DISABLE_LAZY_INSTALLS': '1'})
    log_path = output / 'gate.log'
    with log_path.open('w', encoding='utf-8') as log:
        process = subprocess.run([sys.executable, '-m', 'evals.mission_worker_gate.run', '--child-output', str(output)],
                                 cwd=REPO, env=env, stdin=subprocess.DEVNULL,
                                 stdout=log, stderr=subprocess.STDOUT, check=False, timeout=180)
    result_path = output / 'result.json'
    if process.returncode:
        result = {'status': 'blocked', 'reason': log_path.read_text(encoding='utf-8')[-2500:]}
        result_path.write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    return json.loads(result_path.read_text(encoding='utf-8'))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument('--output', type=Path)
    modes.add_argument('--child-output', type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child_output:
        expected_home = args.child_output / 'state' / 'profiles' / PROFILE
        _require(Path(os.environ['NARA_HOME']) == expected_home and expected_home.is_dir(), 'invalid isolated profile')
        result = _exercise(args.child_output)
        (args.child_output / 'result.json').write_text(json.dumps(result, indent=2) + '\n', encoding='utf-8')
    else:
        result = run(args.output)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
