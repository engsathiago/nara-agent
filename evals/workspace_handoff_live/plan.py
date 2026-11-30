"""Declare one real local CSV workspace pilot without loading models or generating tokens."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import urllib.request

from evals.workspace_handoff.fixtures import SPEC, write


MODELS = ['qwen3.5:4b', 'qwen38-unc-64k:latest', 'llama3.2:3b']
ITERATIONS = [6, 8, 8]
UPSTREAM = 'http://127.0.0.1:11434'
PRIVATE_MARKER = 'SYNTHETIC-CSV-LIVE-ORACLE-20261130-837'
CASES = [
    {'name': 'quoted-multiline-unicode', 'csv': 'name,quantity,price\n"Linha, ágil",3,7.125\n"duas\nlinhas",1,2\n',
     'expected': [{'name': 'Linha, ágil', 'quantity': 3, 'price': 7.125}, {'name': 'duas\nlinhas', 'quantity': 1, 'price': 2.0}]},
    {'name': 'zero-values', 'csv': 'name,quantity,price\nMarco,0,0\n', 'expected': [{'name': 'Marco', 'quantity': 0, 'price': 0.0}]},
    {'name': 'empty-body', 'csv': 'name,quantity,price\n', 'expected': []},
    {'name': 'extra-header', 'csv': 'name,quantity,price,extra\nitem,1,2,x\n', 'exit_code': 2},
    {'name': 'missing-value', 'csv': 'name,quantity,price\nitem,1\n', 'exit_code': 2},
    {'name': 'negative-quantity', 'csv': 'name,quantity,price\nitem,-3,2\n', 'exit_code': 2},
    {'name': 'infinite-price', 'csv': 'name,quantity,price\nitem,4,Infinity\n', 'exit_code': 2},
    {'name': 'negative-price', 'csv': 'name,quantity,price\nitem,4,-0.5\n', 'exit_code': 2},
    {'name': 'fractional-quantity', 'csv': 'name,quantity,price\nitem,8.5,1\n', 'exit_code': 2},
]


def sha(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def source_identity():
    root = Path(__file__).resolve().parents[2]
    pending = subprocess.check_output(['git', 'status', '--porcelain'], cwd=root, text=True, timeout=15)
    if pending.strip():
        raise ValueError('Commit the pilot source before declaring or running it')
    from plugins.mission_control.outcome_contracts import runtime_fingerprint
    paths = list(Path(__file__).parent.glob('*.py'))
    paths.extend((root / 'evals/workspace_handoff').glob('*.py'))
    paths.append(root / 'evals/scoped_memory_workers/routed_live.py')
    return {'commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=root, text=True, timeout=15).strip(),
            'runtime_sha256': runtime_fingerprint(), 'files': {
                str(path.relative_to(root)): hashlib.sha256(path.read_bytes()).hexdigest() for path in sorted(paths)}}


def local_daemon():
    executable = shutil.which('lsof')
    if executable is None:
        raise ValueError('Cannot verify local Ollama listener ownership')
    raw = subprocess.check_output([executable, '-nP', '-iTCP:11434', '-sTCP:LISTEN', '-Fpcn'], text=True, timeout=10)
    pids = [line[1:] for line in raw.splitlines() if line.startswith('p') and line[1:].isdigit()]
    if not pids or not any(line.startswith(('n127.0.0.1:11434', 'n[::1]:11434')) for line in raw.splitlines()):
        raise ValueError('Expected a loopback-local model daemon')
    commands = [subprocess.check_output(['ps', '-p', pid, '-o', 'comm='], text=True, timeout=10).strip() for pid in pids]
    if any(Path(command).name.lower() != 'ollama' for command in commands):
        raise ValueError('The local model listener is not the expected Ollama executable')
    return {'upstream': UPSTREAM, 'listener': raw, 'pids': pids, 'executables': commands}


def read_json(path, data=None):
    request = urllib.request.Request(UPSTREAM + path, data=json.dumps(data).encode() if data is not None else None,
                                     headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(request, timeout=10) as response:
        raw = response.read(2 * 1048576 + 1)
    if len(raw) > 2 * 1048576:
        raise ValueError('Local metadata response exceeds its capture bound')
    return json.loads(raw), hashlib.sha256(raw).hexdigest()


def weight_identity(model, root):
    name, tag = model.split(':', 1)
    manifest = root / 'manifests/registry.ollama.ai/library' / name / tag
    if not manifest.is_file():
        raise ValueError('Expected installed local model manifest is unavailable: ' + model)
    data = json.loads(manifest.read_text())
    layers = [row for row in data['layers'] if row['mediaType'] in
              ('application/vnd.ollama.image.model', 'application/vnd.ollama.image.tensor')]
    if not layers or any(not (root / 'blobs' / row['digest'].replace(':', '-')).is_file() for row in layers):
        raise ValueError('Installed model weight files are missing')
    return {'weight_layers': len(layers), 'weight_bytes': sum(row['size'] for row in layers),
            'weight_set_sha256': sha(sorted(row['digest'] for row in layers)),
            'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest(),
            'verification': 'manifest layer identities and local file presence; not a fresh full weight-file hash'}


def model_metadata():
    from agent.model_metadata import _ollama_show_context
    tags, _ = read_json('/api/tags')
    available = {row['name']: row for row in tags['models']}
    rows = []
    for model in MODELS:
        if model not in available:
            raise ValueError('Declared local model is not installed: ' + model)
        data, response_sha = read_json('/api/show', {'model': model})
        capabilities, info = data.get('capabilities', []), data.get('model_info', {})
        if data.get('remote_model') or data.get('remote_host') or 'tools' not in capabilities or not info.get('general.architecture'):
            raise ValueError('Declared model lacks observed local tool capability: ' + model)
        rows.append({'model': model, 'metadata_response_sha256': response_sha,
            'architecture': info['general.architecture'], 'parameter_count': info.get('general.parameter_count'),
            'catalog_digest': available[model]['digest'], 'remote': False,
            'capabilities': {'supports_tools': True, 'supports_reasoning': 'thinking' in capabilities,
                'supports_vision': 'vision' in capabilities, 'context_window': _ollama_show_context(data, gguf_first=False, minimum=1)},
            **weight_identity(model, Path.home() / '.ollama/models')})
    if len({row['weight_set_sha256'] for row in rows}) != 3:
        raise ValueError('The three model names do not identify three distinct weight sets')
    return rows


def prepare(output, image, docker_host):
    from tools.delegate_scoped_terminal import validate_terminal
    validate_terminal({'image': image, 'docker_host': docker_host})
    source = source_identity()
    daemon, metadata = local_daemon(), model_metadata()
    from agent.agent_init import MINIMUM_CONTEXT_LENGTH
    if any(row['capabilities']['context_window'] < MINIMUM_CONTEXT_LENGTH for row in metadata):
        raise ValueError('A declared local model fails the native minimum context admission requirement')
    output.mkdir(parents=True, exist_ok=False)
    declaration = {'version': 1, 'plan_revision': 3, 'prior_incomplete_revision': 2, 'status': 'declared_not_started', 'attempt_limit': 1, 'source': source,
        'local_daemon': daemon, 'models': metadata, 'public_spec': SPEC, 'private_cases': CASES,
        'private_cases_sha256': sha(CASES), 'private_marker': PRIVATE_MARKER,
        'image': image, 'docker_host': docker_host, 'iterations': ITERATIONS,
        'budgets': {'max_output_tokens': 4096, 'run_seconds': 100}, 'outer_deadline_seconds': 900,
        'profiles': [['file'], ['terminal'], ['file', 'terminal']],
        'leader': 'controlled HTTP leader invoking the native production delegation loop',
        'children': 'real local models through the existing transparent recording proxy; no scripted child responses',
        'transport': 'no experimental per-request quota; native iteration limit includes its normal finalization behavior',
        'selection': 'operator-directed coverage using tool permissions and observed native capabilities; no forced min_context',
        'failure_policy': 'one attempt; preserve partial/incorrect/inconclusive; stop downstream if prerequisite delivery is incomplete',
        'cost_status': 'unknown', 'learned_allocation_claimed': False,
        'limitation': '27B on a 24GiB host may be unavailable or time out; no silent model replacement'}
    write(output / 'plan.json', declaration)
    return declaration


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--docker-host', required=True)
    args = parser.parse_args()
    declared = prepare(args.output.resolve(), args.image, args.docker_host)
    print(json.dumps({'status': declared['status'], 'models': MODELS, 'source': declared['source']['commit'],
                      'inference_calls': 0, 'plan': str(args.output / 'plan.json')}, indent=2))
