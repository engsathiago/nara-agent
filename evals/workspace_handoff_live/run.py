"""One supervised local attempt, native delegation and private executable CSV grading."""

import argparse
import copy
from datetime import UTC, datetime
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from unittest.mock import patch

from evals.automatic_exploration.http_fixture import model_server
from evals.scoped_memory_workers.routed import _remaining
from evals.scoped_memory_workers.routed_live import _office_state, _recording_proxy
from evals.workspace_handoff.fixtures import write
from evals.workspace_handoff.run import MISSION, SESSION, create_mission, joined, parent, read_proofs
from evals.workspace_handoff_live.plan import local_daemon, model_metadata, read_json, source_identity
from evals.workspace_handoff_live.results import classify
from evals.workspace_handoff_live.setup import Leader, configure_live, prepared_task


def snapshot(daemon):
    processes, _ = read_json('/api/ps')
    memory = subprocess.check_output(['ps', '-p', ','.join(daemon['pids']), '-o', 'pid=,rss='], text=True, timeout=10)
    return {'utc': datetime.now(UTC).isoformat(), 'ollama_ps': processes, 'daemon_rss_kib': memory}


def execute(home, url, leader, report, output):
    from nara_cli import lifecycle
    from nara_state import SessionDB
    from plugins.mission_control.learning_runner import ProcessEvaluator
    original, grade = lifecycle.invoke_hook, ProcessEvaluator.__call__
    def observe(name, *args, **kwargs):
        if name == 'subagent_execution':
            report['execution_hooks'].append(copy.deepcopy(kwargs))
            write(output / 'progress.json', report)
        return original(name, *args, **kwargs)
    def evaluate(self, candidate, case):
        report['evaluator_calls'].append(copy.deepcopy(case))
        write(output / 'progress.json', report)
        return grade(self, candidate, case)
    db = SessionDB(db_path=home / 'state.db')
    db.ensure_session(SESSION, source='cli')
    create_mission(SESSION, MISSION)
    agent = parent(db, url)
    try:
        with patch.object(lifecycle, 'invoke_hook', side_effect=observe), patch.object(ProcessEvaluator, '__call__', evaluate):
            previous = None
            for index in range(3):
                prepared, identity = prepared_task(index, previous), f'workspace-live-stage-{index}'
                leader.begin(prepared, identity)
                conversation = agent.run_conversation('Execute the next CSV importer artifact stage.')
                result = joined(conversation, identity)
                candidates = result.get('results') or []
                delivery = candidates[0].get('workspace_delivery') if len(candidates) == 1 else None
                report['steps'].append({'call_id': identity, 'task': prepared, 'joined': result,
                                        'delivery': delivery or {}, 'conversation': conversation})
                report['proofs'] = read_proofs()
                report['memory_samples'].append(snapshot(report['daemon_before']))
                write(output / 'progress.json', report)
                if not delivery or delivery.get('status') != 'completed':
                    report['stopped_after_stage'] = index
                    break
                previous = delivery
        report['office'] = _office_state(MISSION)
    finally:
        agent.close()
        db.close()


def worker(output):
    plan = json.loads((output / 'plan.json').read_text())
    report = {'steps': [], 'proofs': [], 'execution_hooks': [], 'evaluator_calls': [], 'memory_samples': [],
              'cost_status': 'unknown', 'learned_allocation_claimed': False, 'real_children': True}
    started = time.monotonic()
    try:
        report.update(source_before=source_identity(), daemon_before=local_daemon(), models_before=model_metadata())
        if report['source_before'] != plan['source'] or report['models_before'] != plan['models']:
            raise ValueError('Frozen source or local model metadata changed before execution')
        report['ollama_version'], report['ollama_version_response_sha256'] = read_json('/api/version')
        report['memory_samples'].append(snapshot(report['daemon_before']))
        home = output / 'profile'
        home.mkdir()
        os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION='1')
        leader = Leader()
        with _recording_proxy(output / 'wire.jsonl') as (proxy, wire), model_server(leader.reply, ['workspace-leader']) as (url, leader_wire):
            report.update(http=wire, controlled_leader_http=leader_wire)
            configure_live(home, proxy, plan)
            execute(home, url, leader, report, output)
    except Exception as exc:
        logging.exception('Real workspace pilot ended without a complete observation')
        report['error'] = f'{type(exc).__name__}: {exc}'
    finally:
        try:
            report['source_after'] = source_identity()
        except (ValueError, OSError, subprocess.SubprocessError) as exc:
            logging.exception('Cannot confirm unchanged pilot source')
            report['source_after_error'] = f'{type(exc).__name__}: {exc}'
        rows = [{'worker_id': row['worker_id']} for row in report['execution_hooks'] if row.get('worker_id')]
        try:
            report['remaining_containers'] = _remaining(plan['docker_host'], rows)
        except (OSError, subprocess.SubprocessError) as exc:
            logging.exception('Cannot confirm owned worker container cleanup')
            report['cleanup_error'] = f'{type(exc).__name__}: {exc}'
        report['elapsed_seconds'] = time.monotonic() - started
        report['classification'] = classify(report, plan)
        write(output / 'result.json', report)
    return report


def supervise(output):
    plan = json.loads((output / 'plan.json').read_text())
    if source_identity() != plan['source']:
        raise ValueError('Plan source does not match the committed runner')
    admission = json.loads((output / 'preflight.json').read_text())
    if not admission.get('passed') or admission.get('source') != plan['source']:
        raise ValueError('Native constructor preflight must pass on the declared source')
    with (output / 'started.json').open('x') as stream:
        json.dump({'started_utc': datetime.now(UTC).isoformat(), 'attempt': 1}, stream)
    environment = {key: os.environ[key] for key in ('PATH', 'LANG', 'TZ', 'TMPDIR') if key in os.environ}
    environment['PYTHONPATH'] = str(Path(__file__).resolve().parents[2])
    with (output / 'run.log').open('w') as log:
        process = subprocess.Popen([sys.executable, '-m', 'evals.workspace_handoff_live.run', '--output', str(output), '--worker'],
                                   env=environment, stdout=log, stderr=subprocess.STDOUT)
        try:
            exit_code = process.wait(timeout=plan['outer_deadline_seconds'])
            timed_out = False
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=15)
            exit_code, timed_out = process.returncode, True
    status = {'exit_code': exit_code, 'outer_deadline_exceeded': timed_out, 'attempt': 1}
    if timed_out:
        progress = json.loads((output / 'progress.json').read_text()) if (output / 'progress.json').exists() else {}
        rows = [{'worker_id': row['worker_id']} for row in progress.get('execution_hooks', []) if row.get('worker_id')]
        status['remaining_containers_after_owner_exit'] = _remaining(plan['docker_host'], rows)
        status['classification'] = 'inconclusive'
        status['evaluator_cleanup'] = 'unknown: outer process deadline interrupted observation; worker label count does not cover evaluator containers'
    write(output / 'supervisor.json', status)
    return status


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    if args.worker:
        result = worker(args.output.resolve())
        raise SystemExit(0 if result['classification']['status'] == 'completed_observation' else 1)
    print(json.dumps(supervise(args.output.resolve()), indent=2))
