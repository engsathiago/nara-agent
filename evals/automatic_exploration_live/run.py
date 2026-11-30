"""One declared, bounded, local real-model pilot. Never require a challenger win."""

import argparse
import copy
from contextlib import redirect_stdout
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
import urllib.request
from unittest.mock import patch

from evals.automatic_exploration import run as fixture
from evals.automatic_exploration.http_fixture import model_server
from evals.automatic_exploration_live.proxy import Budget, recording_proxy


MODELS = ['qwen3.5:4b', 'llama3.2:3b']
VALUES = {'primary': [9, 16, 22], 'next': [7, 18, 21]}


def metadata():
    rows = []
    for model in MODELS:
        body = json.dumps({'model': model}).encode()
        request = urllib.request.Request('http://127.0.0.1:11434/api/show', data=body,
                                         headers={'Content-Type': 'application/json'})
        with urllib.request.urlopen(request, timeout=10) as response:
            raw = response.read(1048577)
        if len(raw) > 1048576:
            raise ValueError('Model metadata exceeds declared capture bound')
        value = json.loads(raw)
        if value.get('remote_host') or value.get('remote_model') or 'tools' not in value.get('capabilities', []):
            raise ValueError('A model is remote or does not advertise tool support')
        if not value.get('model_info', {}).get('general.architecture'):
            raise ValueError('Local architecture metadata absent')
        rows.append({'model': model, 'response_sha256': hashlib.sha256(raw).hexdigest(), 'response': value})
    return rows


def identity():
    root = Path(__file__).resolve().parents[2]
    return {'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True, timeout=15).strip(),
            'tracked_working_diff_sha256': hashlib.sha256(subprocess.check_output(
                ['git', 'diff', 'HEAD', '--'], cwd=root, timeout=15)).hexdigest(),
            'files': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                      for path in Path(__file__).parent.glob('*.py')},
            'controlled_harness': {path.name: hashlib.sha256(path.read_bytes()).hexdigest()
                                  for path in Path(fixture.__file__).parent.glob('*.py')}}


def prepare(output, source_plan):
    output.mkdir(parents=True, exist_ok=False)
    plan = json.loads(source_plan.read_text())
    plan.update(status='declared_not_started', source=identity(), real_metadata=metadata(),
                declared_values=VALUES, grace_call_note=(
                    'Core permits a grace call for a Codex reasoning-only stall after fallback. Scoped workers here '
                    'use custom chat completions, reasoning disabled and fallback_model=[]. Nonetheless max_iterations '
                    'is not treated as a universal hard request limit. Proxy per-worker/global quotas are experiment-only '
                    'and a refusal is recorded as incomplete, never silently equated to an incorrect answer.'))
    fixture._write(output / 'plan.json', plan)


def configure(home, url, plan):
    fixture._configure(home, url, plan['profiles']['image'], plan['profiles']['docker_host'], 'success')
    config_path = home / 'config.yaml'
    config = json.loads(config_path.read_text())
    delegation = config['delegation']
    delegation.update(max_iterations=2, max_concurrent_children=1)
    backend = delegation['backends']['nara-measured']
    for route, model in zip(backend['routes'], plan['real_metadata']):
        info = model['response']
        windows = [v for k, v in info['model_info'].items() if k.endswith('.context_length') and isinstance(v, int)]
        route.update(model=model['model'], worker_profile={'version': 1, 'toolsets': ['terminal'], 'max_iterations': 2},
                     capabilities={'supports_tools': 'tools' in info['capabilities'],
                                   'supports_reasoning': 'thinking' in info['capabilities'],
                                   'supports_vision': 'vision' in info['capabilities'], 'context_window': max(windows)})
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles']['legiao:metrics_reader']['max_iterations'] = 2
    fixture._write(config_path, config)
    fixture._write(home / 'oracle.json', {'private_marker': fixture.ORACLE_ONLY, 'values': VALUES})
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    store = TemporalMemoryStore(home / 'memories' / 'nara-temporal.db')
    records = {}
    for key, values in VALUES.items():
        content = json.dumps({'values': values, 'unit': 'items'})
        row = store.add(content, memory_id='exploration-' + key, layer='semantic', source_type='fixture',
                        source_ref='declared-real-exploration-development', status='active')
        records[key] = {'memory_id': row['memory_id'], 'content': content}
    return records


def execute(home, leader_url, leader, leader_http, records, budget, report, output):
    from nara_cli import lifecycle
    from plugins.mission_control.learning_runner import ProcessEvaluator
    original, evaluate = lifecycle.invoke_hook, ProcessEvaluator.__call__
    captured, evaluations = [], []
    report.update(execution_hooks=captured, evaluator_calls=evaluations)

    def observe(name, *args, **kwargs):
        if name == 'subagent_execution':
            captured.append(copy.deepcopy(kwargs))
            budget.observe(kwargs)
            fixture._write(output / 'lifecycle.json', captured)
        return original(name, *args, **kwargs)

    def observe_grade(self, candidate, case):
        evaluations.append(copy.deepcopy(case))
        fixture._write(output / 'evaluator-calls.json', evaluations)
        return evaluate(self, candidate, case)

    with patch.object(lifecycle, 'invoke_hook', side_effect=observe), patch.object(ProcessEvaluator, '__call__', observe_grade):
        # HTTP length counters span both endpoints, so native replays cannot hide a child request.
        http = CombinedCalls(leader_http, budget.records)
        return fixture._run_steps(home, leader_url, leader, http, records, evaluations)


class CombinedCalls:
    def __init__(self, leader, real):
        self.leader, self.real = leader, real

    def __len__(self):
        return len(self.leader) + len(self.real)


def run(output):
    plan = json.loads((output / 'plan.json').read_text())
    if plan['source'] != identity():
        raise ValueError('Declared source changed; no inference started')
    with (output / 'started.json').open('x', encoding='utf-8') as stream:
        json.dump({'source': identity(), 'time': time.time()}, stream)
    home = output / 'profile'
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION='1')
    leader = fixture.ControlledModels('real-children-use-separate-endpoint', home)
    budget = Budget(MODELS, output / 'real-http.jsonl')
    report = {'source': identity(), 'development_only': True, 'controlled_leader': True,
              'child_metadata_simulated': False, 'model_quality_gain_claimed': False,
              'attempt': 1, 'plan': plan, 'real_http': budget.records}
    started = time.monotonic()
    try:
        with recording_proxy(budget) as real_url, model_server(leader.reply, ['exploration-leader']) as (leader_url, leader_http):
            records = configure(home, real_url, plan)
            report.update(records=records, leader_http=leader_http, issued_tasks=leader.calls_issued)
            report.update(execute(home, leader_url, leader, leader_http, records, budget, report, output))
            report.update(fixture._receipts(report))
        from evals.scoped_memory_workers.routed import _remaining
        rows = [row for step in report['steps'] for row in step['joined'].get('results', [])]
        rows.extend(report['next_mission']['joined'].get('results', []))
        report['remaining_owned_containers'] = _remaining(plan['profiles']['docker_host'], rows)
    except Exception as exc:
        logging.exception('Real pilot ended without a complete result; no retry')
        report['error'] = f'{type(exc).__name__}: {exc}'
    report.update(elapsed_seconds=time.monotonic() - started, proxy_admitted_chats=budget.total,
                  proxy_worker_counts=budget.counts, proxy_fatal=budget.fatal,
                  proxy_lifecycle=budget.lifecycle)
    from evals.automatic_exploration_live.results import classify
    report.update(classify(report))
    fixture._write(output / 'result.json', report)
    return report


def supervise(output):
    command = [sys.executable, '-m', 'evals.automatic_exploration_live.run', '--output', str(output), '--worker']
    try:
        completed = subprocess.run(command, timeout=900, check=False)
        return completed.returncode
    except subprocess.TimeoutExpired:
        # subprocess.run kills only this owned child; worker owner-pipe EOF invokes native cleanup.
        fixture._write(output / 'deadline.json', {'status': 'inconclusive', 'reason': 'experimental_900_second_deadline',
                                                 'retry': False, 'native_cleanup_requires_confirmation': True})
        return 1


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--prepare', type=Path)
    parser.add_argument('--worker', action='store_true')
    args = parser.parse_args()
    if args.prepare:
        prepare(args.output.resolve(), args.prepare.resolve())
    elif args.worker:
        with redirect_stdout(sys.stderr):
            result = run(args.output.resolve())
        print(json.dumps(result, ensure_ascii=False, indent=2))
        raise SystemExit(0 if result['experiment_integrity_passed'] else 1)
    else:
        raise SystemExit(supervise(args.output.resolve()))
