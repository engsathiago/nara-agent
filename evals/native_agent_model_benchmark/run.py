"""Compare installed local models through actual Nara terminal calls and ZIP artifacts.

This is an opt-in diagnostic benchmark, never an automatic model promotion.
"""

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import ProxyHandler, build_opener
import zipfile

from evals.native_agent_model_benchmark.cases import CASES, validate_cases
from plugins.mission_control.study_oracle_zip import calibrate, grade_manifest, reference_manifest


EVIDENCE_FILES = ('request.json', 'source.zip', 'manifest.json', 'evaluation.json', 'usage.json',
                  'agent-tool-trace.json', 'agent.stdout', 'agent.stderr',
                  'profile/oracle-gateway.json', 'profile/oracle-gateway.stdout',
                  'profile/oracle-gateway.stderr', 'worker-result.json',
                  'worker.stdout', 'worker.stderr')


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2), encoding='utf-8')


def digest(path):
    with path.open('rb') as handle:
        return hashlib.file_digest(handle, 'sha256').hexdigest()


def local_endpoint(url):
    parsed = urlsplit(url)
    if (parsed.scheme != 'http' or parsed.hostname not in {'127.0.0.1', 'localhost', '::1'}
            or parsed.username or parsed.password or parsed.path not in {'', '/'}
            or parsed.query or parsed.fragment):
        raise ValueError('benchmark requires a local HTTP Ollama endpoint without credentials')
    return url.rstrip('/')


def installed_models(endpoint, names):
    opener = build_opener(ProxyHandler({}))
    with opener.open(endpoint + '/api/tags', timeout=10) as response:
        rows = json.load(response)['models']
    found = {row['name']: row['digest'] for row in rows if isinstance(row, dict)
             and isinstance(row.get('name'), str) and isinstance(row.get('digest'), str)}
    missing = [name for name in names if name not in found]
    if missing:
        raise ValueError('models absent from local Ollama: ' + ', '.join(missing))
    return [{'name': name, 'digest': found[name]} for name in names]


def runtime_identity(root):
    revision = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root, capture_output=True,
                              text=True, encoding='utf-8', timeout=10, check=False)
    status = subprocess.run(['git', 'status', '--porcelain'], cwd=root, capture_output=True,
                            text=True, encoding='utf-8', timeout=10, check=False)
    return {'commit': revision.stdout.strip() if revision.returncode == 0 else None,
            'dirty': bool(status.stdout) if status.returncode == 0 else None,
            'python': sys.version.split()[0]}


def verify_archive(path, case):
    try:
        with zipfile.ZipFile(path) as archive:
            infos = archive.infolist()
            if [info.filename for info in infos] != [row['name'] for row in case['members']]:
                return False
            return all(archive.read(row['name']) == row['text'].encode('utf-8')
                       for row in case['members'])
    except (OSError, ValueError, zipfile.BadZipFile, KeyError):
        return False


def audit_case(folder, request, worker, *, elapsed_seconds, process_exit_code):
    """Recompute the outcome from on-disk evidence instead of trusting worker text."""
    evidence = {name: digest(folder / name) for name in EVIDENCE_FILES if (folder / name).is_file()}
    base = {'case_id': request['case']['case_id'], 'model': request['model'],
            'model_digest': request['model_digest'], 'repeat': request['repeat'],
            'elapsed_seconds': round(elapsed_seconds, 3), 'process_exit_code': process_exit_code,
            'evidence_sha256': evidence}
    if not isinstance(worker, dict) or worker.get('status') != 'scored':
        return {**base, 'status': 'unscored', 'error_type': worker.get('error_type') if isinstance(worker, dict) else 'MissingWorkerReceipt',
                'reason': worker.get('reason') if isinstance(worker, dict) else 'worker did not produce a receipt'}
    archive, report_path = folder / 'source.zip', folder / 'evaluation.json'
    if not archive.is_file() or not report_path.is_file() or not verify_archive(archive, request['case']):
        return {**base, 'status': 'unscored', 'error_type': 'EvidenceMismatch',
                'reason': 'source archive is missing or differs from the frozen case'}
    try:
        report = json.loads(report_path.read_text(encoding='utf-8-sig'))
        observed = json.loads((folder / 'manifest.json').read_text(encoding='utf-8-sig')) if (folder / 'manifest.json').is_file() else None
        trace = json.loads((folder / 'agent-tool-trace.json').read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return {**base, 'status': 'unscored', 'error_type': 'EvidenceMismatch',
                'reason': 'evaluation or native tool trace is unavailable or invalid'}
    if not isinstance(report, dict) or not isinstance(trace, dict):
        return {**base, 'status': 'unscored', 'error_type': 'EvidenceMismatch',
                'reason': 'evaluation and native tool trace must be objects'}
    expected = reference_manifest(archive)
    score = grade_manifest(observed, expected)
    if (process_exit_code != 0 or report.get('case_id') != request['case']['case_id']
            or report.get('model') != request['model'] or report.get('score') != score
            or worker.get('score') != score or report.get('observed') != observed
            or report.get('expected') != expected or report.get('archive_sha256') != digest(archive)
            or report.get('tool_trace') != trace
            or trace.get('state') != 'available'
            or trace.get('tool_call_count') != trace.get('tool_result_count')):
        return {**base, 'status': 'unscored', 'error_type': 'EvidenceMismatch',
                'reason': 'worker, oracle and archived native trace disagree'}
    names = trace.get('tool_names', [])
    terminal_calls = names.count('terminal') if isinstance(names, list) else 0
    usage = report.get('usage', {})
    cost_status = usage.get('cost_status') if isinstance(usage, dict) else None
    total_usage = usage.get('total_including_auxiliary') if isinstance(usage, dict) else None
    estimated_cost = total_usage.get('estimated_cost_usd') if isinstance(total_usage, dict) else None
    return {**base, 'status': 'scored', 'oracle_score': score,
            'native_score': score if terminal_calls else 0.0,
            'terminal_calls': terminal_calls, 'tool_calls': trace['tool_call_count'],
            'completion_mode': report.get('completion_mode'),
            'turn_exit_reason': usage.get('turn_exit_reason') if isinstance(usage, dict) else None,
            'total_tokens': usage.get('total_tokens') if isinstance(usage, dict) else None,
            'cost_status': cost_status,
            'estimated_cost_usd': estimated_cost if cost_status in {'actual', 'estimated', 'included'} else None}


def _terminate_group(child):
    if child.poll() is not None:
        return
    os.killpg(child.pid, signal.SIGTERM)
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(child.pid, signal.SIGKILL)
        child.wait(timeout=5)


def execute_case(folder, request, *, case_timeout):
    folder.mkdir(parents=True)
    (folder / 'profile').mkdir()
    request_path = folder / 'request.json'
    write_json(request_path, request)
    env = {key: value for key, value in os.environ.items()
           if key in {'PATH', 'SYSTEMROOT', 'WINDIR', 'TZ', 'LANG'}}
    inherited_paths = os.environ.get('PYTHONPATH', '')
    pythonpath = os.pathsep.join(part for part in (request['runtime_root'], inherited_paths) if part)
    env.update(NARA_HOME=str(folder / 'profile'), PYTHONPATH=pythonpath)
    command = [sys.executable, '-m', 'evals.native_agent_model_benchmark.worker', str(request_path)]
    started = time.monotonic()
    with (folder / 'worker.stdout').open('w', encoding='utf-8') as stdout, \
            (folder / 'worker.stderr').open('w', encoding='utf-8') as stderr:
        child = subprocess.Popen(command, cwd=folder, env=env, stdout=stdout, stderr=stderr,
                                 start_new_session=True)
        try:
            exit_code = child.wait(timeout=case_timeout)
        except subprocess.TimeoutExpired:
            _terminate_group(child)
            exit_code = child.returncode
    elapsed = time.monotonic() - started
    receipt_path = folder / 'worker-result.json'
    try:
        receipt = json.loads(receipt_path.read_text(encoding='utf-8-sig'))
    except (FileNotFoundError, ValueError):
        receipt = {'status': 'unscored', 'error_type': 'OuterTimeout' if elapsed >= case_timeout else 'MissingWorkerReceipt',
                   'reason': 'native case exceeded the outer deadline' if elapsed >= case_timeout else 'worker did not finish a receipt'}
    return audit_case(folder, request, receipt, elapsed_seconds=elapsed, process_exit_code=exit_code)


def summarize(results, models):
    by_model = []
    for model in models:
        rows = [row for row in results if row['model'] == model['name']]
        scored = [row for row in rows if row['status'] == 'scored']
        by_model.append({'model': model['name'], 'digest': model['digest'],
                         'cases': len(rows), 'scored': len(scored), 'unscored': len(rows) - len(scored),
                         'native_successes': sum(row['native_score'] == 1 for row in scored),
                         'native_success_rate_on_scored_cases':
                             sum(row['native_score'] == 1 for row in scored) / len(scored) if scored else None,
                         'mean_terminal_calls_on_scored_cases':
                             sum(row['terminal_calls'] for row in scored) / len(scored) if scored else None})
    return {'models': by_model, 'auto_promoted': False,
            'interpretation': 'Small opt-in ZIP sample; no statistical model ranking or learned-skill claim.'}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', action='append', required=True, help='Installed local Ollama model; repeat to compare')
    parser.add_argument('--repeats', type=int, default=1, help='Same frozen cases per model, 1-3 repeats')
    parser.add_argument('--output', type=Path, help='New output directory; omitted creates a disposable temp directory')
    parser.add_argument('--ollama-url', default='http://127.0.0.1:11434')
    parser.add_argument('--case-timeout', type=int, default=150, help='Same outer limit for all cases, 120-240 seconds')
    args = parser.parse_args()
    if (not 1 <= len(args.model) <= 5 or len(set(args.model)) != len(args.model)
            or any(not name or len(name) > 200 for name in args.model)):
        parser.error('provide 1-5 distinct model names')
    if not 1 <= args.repeats <= 3 or not 120 <= args.case_timeout <= 240:
        parser.error('repeats must be 1-3 and case-timeout must be 120-240 seconds')
    if os.name != 'posix':
        parser.error('this optional native benchmark currently requires POSIX process-group cleanup')
    endpoint = local_endpoint(args.ollama_url)
    models = installed_models(endpoint, args.model)
    cases = validate_cases(CASES)
    calibration = calibrate()
    if not calibration['passed']:
        raise ValueError('ZIP oracle calibration failed; native benchmark refused to run')
    repo = Path(__file__).resolve().parents[2]
    identity = runtime_identity(repo)
    output = args.output.expanduser().resolve() if args.output else Path(tempfile.mkdtemp(prefix='nara-native-model-bench-'))
    if args.output:
        output.mkdir(parents=True, exist_ok=False)
    protocol = {'schema_version': 1, 'task_family': 'zip-manifest', 'cases': cases,
                'models': models, 'repeats': args.repeats, 'case_timeout_seconds': args.case_timeout,
                'runtime': identity, 'oracle_sha256': digest(repo / 'plugins/mission_control/study_oracle_zip.py'),
                'calibration': calibration}
    write_json(output / 'protocol.json', protocol)
    print('profile:', output, flush=True)
    results = []
    for model_index, model in enumerate(models):
        for repeat in range(args.repeats):
            for case_index, case in enumerate(cases):
                folder = output / f'model-{model_index:02d}' / f'repeat-{repeat + 1:02d}' / f'case-{case_index:02d}'
                request = {'case': case, 'model': model['name'], 'model_digest': model['digest'],
                           'repeat': repeat + 1, 'runtime_root': str(repo), 'runtime_identity': identity,
                           'base_url': endpoint + '/v1'}
                row = execute_case(folder, request, case_timeout=args.case_timeout)
                results.append(row)
                print(model['name'], case['case_id'], 'repeat', repeat + 1, row['status'],
                      row.get('native_score'), flush=True)
                write_json(output / 'summary.json', {'protocol_sha256': digest(output / 'protocol.json'),
                           'results': results, 'aggregate': summarize(results, models)})
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
