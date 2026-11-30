"""Declared CSV development task and controlled HTTP responses; no model quality claim."""

import hashlib
import json
from pathlib import Path
import shlex

MODELS = ['workspace-spec-model', 'workspace-code-model', 'workspace-review-model']
SPECIALISTS = ['csv_spec', 'csv_code', 'csv_review']
GOALS = ['requisitos contrato especificacao csv', 'implementar programar conversor csv', 'revisar testar validar conversor csv']
CATEGORIES = ['workspace_spec', 'workspace_code', 'workspace_review']
PROFILES = [['file'], ['terminal'], ['file', 'terminal']]
FILE_TOOLS = {'read_file', 'write_file', 'search_files', 'patch'}
PARENT_ONLY = 'SYNTHETIC-WORKSPACE-PARENT-174'
HOST_ONLY = 'SYNTHETIC-WORKSPACE-HOST-285'
ORACLE_ONLY = 'SYNTHETIC-WORKSPACE-ORACLE-396'
INBOX = '/opt/nara-worker/inbox'
OUTBOX = '/opt/nara-worker/outbox'
SPEC = {'version': 1, 'command': 'python converter.py INPUT.csv OUTPUT.json',
        'columns': ['name', 'quantity', 'price'], 'unicode': True, 'quoted_fields': True,
        'quantity': 'non-negative integer', 'price': 'finite non-negative number',
        'invalid_input': 'exit 2 and no output file', 'output': 'JSON array preserving CSV order'}
SOURCE = '''import csv
import json
import math
from pathlib import Path
import sys


def convert(source, target):
    rows = []
    with open(source, newline='', encoding='utf-8') as stream:
        reader = csv.DictReader(stream, strict=True)
        if reader.fieldnames != ['name', 'quantity', 'price']:
            raise ValueError('headers')
        for row in reader:
            if set(row) != {'name', 'quantity', 'price'} or any(value is None for value in row.values()):
                raise ValueError('row shape')
            quantity, price = int(row['quantity']), float(row['price'])
            if quantity < 0 or price < 0 or not math.isfinite(price):
                raise ValueError('numeric bounds')
            rows.append(dict(name=row['name'], quantity=quantity, price=price))
    Path(target).write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')


if __name__ == '__main__':
    try:
        if len(sys.argv) != 3:
            raise ValueError('arguments')
        convert(sys.argv[1], sys.argv[2])
    except (ValueError, OSError, csv.Error):
        raise SystemExit(2)
'''


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def configure(home, url, image, docker_host):
    catalog = home / 'legiao' / 'data'
    catalog.mkdir(parents=True)
    write(catalog / 'agents.json', {'schemaVersion': 1, 'agents': [
        {'id': name, 'nome': name, 'categoria': name, 'resumo': goal, 'pedido': goal,
         'orquestrador': False, 'encadeia': []} for name, goal in zip(SPECIALISTS, GOALS)]})
    write(catalog / 'commands.json', {'schemaVersion': 1, 'commands': [
        {'name': name, 'description': goal, 'instructions': 'SYNTHETIC-WORKSPACE-' + name + '. Complete the assigned CSV artifact.'}
        for name, goal in zip(SPECIALISTS, GOALS)]})
    oracle = home / 'private-oracle.json'
    write(oracle, {'private_marker': ORACLE_ONLY, 'spec': SPEC,
        'subject_runtime': {'image': image, 'docker_host': docker_host}, 'cases': [
        {'name': 'quoted-unicode', 'csv': 'name,quantity,price\n"Café, azul",2,4.25\nSão Luís,0,0\n',
         'expected': [{'name': 'Café, azul', 'quantity': 2, 'price': 4.25}, {'name': 'São Luís', 'quantity': 0, 'price': 0.0}]},
        {'name': 'header-only', 'csv': 'name,quantity,price\n', 'expected': []},
        {'name': 'missing-column', 'csv': 'name,quantity\nwrong,2\n', 'exit_code': 2},
        {'name': 'invalid-integer', 'csv': 'name,quantity,price\nwrong,2.5,3\n', 'exit_code': 2},
        {'name': 'nonfinite', 'csv': 'name,quantity,price\nwrong,2,nan\n', 'exit_code': 2}]})
    evaluator = Path(__file__).with_name('evaluator.py').resolve()
    settings = {'routes': [{'provider': 'custom', 'model': model, 'base_url': url,
        'worker_profile': {'version': 1, 'toolsets': profile, 'max_iterations': 5},
        'capabilities': {'supports_tools': True, 'supports_reasoning': index < 2, 'context_window': 65536}}
        for index, (model, profile) in enumerate(zip(MODELS, PROFILES))],
        'scoped_workspace': {'terminal': {'image': image, 'docker_host': docker_host},
            'budgets': {'max_output_tokens': 2048, 'run_seconds': 90},
            'output_contracts': {category: {'version': 1, 'required_paths': paths, 'allow_extra_files': False,
                'max_files': 3, 'max_total_bytes': 65536, 'max_file_bytes': 32768}
                for category, paths in zip(CATEGORIES, [['spec.json'], ['converter.py'], ['converter.py', 'report.json']])}},
        'outcome_evaluators': {category: {'version': 1, 'evaluator_path': str(evaluator),
            'sha256': hashlib.sha256(evaluator.read_bytes()).hexdigest(), 'criterion': 'csv-file-delivery-v1',
            'pass_score': 1.0, 'timeout_seconds': 90, 'oracle_path': str(oracle)} for category in CATEGORIES}}
    from nara_cli.config import atomic_config_write
    atomic_config_write(home / 'config.yaml', {'updates': {'check': False}, 'models_dev': {'url': 'http://127.0.0.1:9/api.json'},
        'skills': {'creation_nudge_interval': 0}, 'memory': {'nudge_interval': 0},
        'tools': {'tool_search': {'enabled': 'off'}},
        'plugins': {'enabled': ['mission_control'], 'entries': {'mission_control': {'settings': {
            'legiao_path': str(catalog.parent), 'specialist_worker_profiles': {
                'legiao:' + name: {'version': 1, 'toolsets': profile, 'max_iterations': 5}
                for name, profile in zip(SPECIALISTS, PROFILES)}}}}},
        'delegation': {'backend': 'nara-measured', 'max_iterations': 5, 'max_concurrent_children': 1,
            'oneshot_max_children': 8, 'backends': {'nara-measured': settings}}})
    (home / 'SOUL.md').write_text(HOST_ONLY)


def task(index, delivery=None):
    context = ('Create the actual files in ' + OUTBOX + '. Read the granted request from /opt/nara-worker/context.json.'
               if index == 0 else 'Use the authorized files in ' + INBOX + ' and deliver the completed CSV artifacts in ' + OUTBOX + '.')
    required = [['write_file'], ['terminal'], ['read_file', 'terminal']][index]
    result = {'goal': GOALS[index], 'context': context, 'execution': 'scoped_workspace',
              'task_category': CATEGORIES[index], 'memory_ids': ['csv-public-request'] if index == 0 else [], 'required_tools': required}
    if delivery is not None:
        path = 'spec.json' if index == 1 else 'converter.py'
        result['input_artifacts'] = [{'delivery_id': delivery['delivery_id'], 'source_path': path, 'path': path}]
    return result


def tool_call(name, arguments, identity):
    return {'role': 'assistant', 'content': '', 'tool_calls': [{'id': identity, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(arguments)}}]}


class ControlledModels:
    def __init__(self):
        self.task = None
        self.call_id = None
        self.issued = False
        self.observations = []
        self.partial = False

    def begin(self, prepared, call_id, *, partial=False):
        self.task, self.call_id, self.issued, self.partial = prepared, call_id, False, partial

    def reply(self, body):
        if body['model'] == 'workspace-leader':
            if self.issued:
                return {'role': 'assistant', 'content': 'CONTROLLED-LEADER-RECEIVED-DELIVERY'}
            self.issued = True
            return tool_call('delegate_task', {'tasks': [self.task]}, self.call_id)
        index = MODELS.index(body['model'])
        wire = json.dumps(body, ensure_ascii=False)
        tools = {row['function']['name'] for row in body.get('tools', [])}
        expected = [FILE_TOOLS, {'terminal'}, FILE_TOOLS | {'terminal'}][index]
        if tools != expected or 'SYNTHETIC-WORKSPACE-' + SPECIALISTS[index] not in wire:
            raise ValueError('Wrong specialist or actual callable tool surface')
        if any(marker in wire for marker in (PARENT_ONLY, HOST_ONLY, ORACLE_ONLY)):
            raise ValueError('Unforwarded private context reached worker')
        results = [row for row in body['messages'] if row.get('role') == 'tool']
        self.observations.append({'model': body['model'], 'tools': sorted(tools), 'tool_results': results})
        if results:
            last = json.loads(results[-1]['content'])
            if last.get('error') or last.get('exit_code', 0) != 0:
                raise ValueError('Native workspace tool failed before the declared controlled next step')
        if index == 0 and len(results) == 1 and 'csv-public-request' not in results[0]['content']:
            raise ValueError('File specialist did not read its granted request')
        return self.step(index, results)

    def step(self, index, results):
        if self.partial:
            return {'role': 'assistant', 'content': 'Intentionally incomplete declared fixture'}
        if index == 0 and not results:
            return tool_call('read_file', {'path': '/opt/nara-worker/context.json'}, 'read-granted-request')
        if index == 0 and len(results) == 1:
            return tool_call('write_file', {'path': OUTBOX + '/spec.json', 'content': json.dumps(SPEC)}, 'write-spec')
        if index == 1 and not results:
            code = ('import json,pathlib; spec=json.load(open(' + repr(INBOX + '/spec.json') + ')); '
                    'assert spec["columns"]==["name","quantity","price"]; '
                    'pathlib.Path(' + repr(OUTBOX + '/converter.py') + ').write_text(' + repr(SOURCE) + '); print("source written")')
            return tool_call('terminal', {'command': 'python -c ' + shlex.quote(code)}, 'implement-converter')
        if index == 2 and not results:
            return tool_call('read_file', {'path': INBOX + '/converter.py'}, 'review-source')
        if index == 2 and len(results) == 1:
            code = ('import hashlib,json,pathlib,subprocess; p=pathlib.Path(' + repr(INBOX + '/converter.py') + '); '
                    'pathlib.Path("public.csv").write_text("name,quantity,price\\nPublic,2,3.5\\n"); '
                    'r=subprocess.run(["python",str(p),"public.csv","public.json"],check=True); '
                    'assert json.load(open("public.json"))==[dict(name="Public",quantity=2,price=3.5)]; '
                    'raw=p.read_bytes(); pathlib.Path(' + repr(OUTBOX + '/converter.py') + ').write_bytes(raw); '
                    'pathlib.Path(' + repr(OUTBOX + '/report.json') + ').write_text(json.dumps(dict(public_test_passed=True,'
                    'source_sha256=hashlib.sha256(raw).hexdigest()))); print("public case passed")')
            return tool_call('terminal', {'command': 'python -c ' + shlex.quote(code)}, 'execute-review')
        return {'role': 'assistant', 'content': 'Artifact delivered; summary is not grading evidence.'}
