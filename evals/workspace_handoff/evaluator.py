"""Independent private CSV cases executed against verified delivery bytes, never worker summaries."""

import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import uuid


def _files(case):
    files = {}
    for row in case['artifacts']:
        raw = base64.b64decode(row['content_base64'], validate=True)
        if len(raw) != row['size_bytes'] or hashlib.sha256(raw).hexdigest() != row['sha256']:
            raise ValueError('Evaluator received inconsistent delivered bytes')
        files[row['path']] = raw
    return files


SUBJECT_RUNNER = """import json,pathlib,subprocess,sys
request=json.load(sys.stdin)
pathlib.Path('converter.py').write_text(request['source'],encoding='utf-8')
pathlib.Path('input.csv').write_text(request['csv'],encoding='utf-8')
result=subprocess.run([sys.executable,'converter.py','input.csv','output.json'],capture_output=True,timeout=3,check=False)
output=pathlib.Path('output.json')
raw=output.read_text() if output.exists() and output.stat().st_size<=65536 else None
print(json.dumps(dict(exit_code=result.returncode,output_exists=output.exists(),output=raw)))
"""


def _subject(source, csv_input, runtime):
    from tools.environments.docker import find_docker
    docker = find_docker()
    name = 'nara-csv-evaluator-' + uuid.uuid4().hex
    environment = {key: value for key, value in os.environ.items() if key in ('PATH', 'LANG', 'TZ')}
    environment['DOCKER_HOST'] = runtime['docker_host']
    command = [docker, 'run', '--pull', 'never', '--name', name, '--network', 'none', '--read-only',
               '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges', '--user', '65534:65534',
               '--memory', '256m', '--cpus', '1', '--pids-limit', '64',
               '--tmpfs', '/work:rw,nosuid,nodev,size=16m,mode=1777', '-w', '/work', '-i',
               runtime['image'], 'python', '-c', SUBJECT_RUNNER]
    try:
        process = subprocess.run(command, input=json.dumps({'source': source, 'csv': csv_input}),
                                 text=True, capture_output=True, timeout=12, env=environment, check=False)
        if process.returncode:
            raise ValueError('Isolated evaluator subject did not return a receipt')
        observed = json.loads(process.stdout)
        container = json.loads(subprocess.check_output([docker, 'inspect', name], env=environment, timeout=5))[0]
        isolation = {'container': name, 'network': container['HostConfig']['NetworkMode'],
                     'host_mounts': container['Mounts'], 'readonly_rootfs': container['HostConfig']['ReadonlyRootfs'],
                     'user': container['Config']['User'], 'image_id': container['Image']}
    finally:
        subprocess.run([docker, 'rm', '-f', name], env=environment, capture_output=True, timeout=5, check=False)
    remaining = subprocess.check_output([docker, 'ps', '-aq', '--filter', 'name=^/' + name + '$'],
                                        env=environment, timeout=5).strip()
    return observed, {**isolation, 'remaining': bool(remaining)}


def _run_case(source, case, runtime):
    received, isolation = _subject(source, case['csv'], runtime)
    expected_code = case.get('exit_code', 0)
    correct = received['exit_code'] == expected_code
    observed = None
    if expected_code == 0:
        if received['output'] is not None:
            observed = json.loads(received['output'])
        correct = correct and observed == case['expected']
    else:
        correct = correct and not received['output_exists']
    return {'name': case['name'], 'passed': correct and not isolation['remaining'] and not isolation['host_mounts']
                and isolation['network'] == 'none' and isolation['readonly_rootfs'],
            'exit_code': received['exit_code'], 'observed': observed,
            'output_exists': received['output_exists'], 'isolation': isolation}


def evaluate(request):
    case = request['case']
    files = _files(case)
    category = case['task']['category']
    proof = {'category': category, 'oracle_received': bool(case['oracle']['private_marker']),
             'worker_id': case['execution']['identity']['worker_id'], 'checks': [],
             'artifact_sha256': {name: hashlib.sha256(raw).hexdigest() for name, raw in files.items()}}
    if category == 'workspace_spec':
        proof['checks'].append({'name': 'specification', 'passed': json.loads(files['spec.json']) == case['oracle']['spec']})
    else:
        source = files['converter.py'].decode('utf-8')
        proof['checks'].extend(_run_case(source, item, case['oracle']['subject_runtime']) for item in case['oracle']['cases'])
        if category == 'workspace_review':
            report = json.loads(files['report.json'])
            proof['checks'].append({'name': 'public-review-receipt', 'passed': report.get('public_test_passed') is True
                and report.get('source_sha256') == hashlib.sha256(files['converter.py']).hexdigest()})
    proof['score'] = float(all(row['passed'] for row in proof['checks']))
    Path('proof.json').write_text(json.dumps(proof), encoding='utf-8')
    return {'score': proof['score'], 'artifact_paths': ['proof.json'],
            'feedback': 'Independent private CSV execution on verified delivered artifact bytes.'}


if __name__ == '__main__':
    print(json.dumps(evaluate(json.load(sys.stdin))))
