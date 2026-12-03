"""Bounded JSON contract for artifact bytes crossing the native scoped worker boundary."""

import base64
import hashlib
import re
from pathlib import PurePosixPath

from agent.execution_evidence import digest

MAX_FILES = 20
MAX_BYTES = 1048576
FILE_TOOLS = frozenset({'read_file', 'search_files', 'write_file', 'patch'})
PROFILES = {('file',): FILE_TOOLS, ('terminal',): frozenset({'terminal'}),
            ('file', 'terminal'): FILE_TOOLS | {'terminal'}}


def relative_path(value):
    if (not isinstance(value, str) or not 0 < len(value.encode()) <= 512
            or any(ord(char) < 32 for char in value) or '\\' in value):
        raise ValueError('Workspace path is not a bounded relative POSIX path')
    path = PurePosixPath(value)
    if (not path.parts or path.is_absolute() or path.as_posix() != value or len(path.parts) > 8
            or any(part in ('.', '..') or len(part.encode()) > 128 for part in path.parts)):
        raise ValueError('Workspace path is not canonical or escapes its root')
    return value


def identifier(value):
    if not isinstance(value, str) or not 0 < len(value) <= 128 or any(ord(char) < 32 for char in value):
        raise ValueError('Invalid workspace artifact identity')
    return value


def sha256(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Invalid workspace digest')
    return value


def bounded_int(value, minimum, maximum):
    if type(value) is not int or not minimum <= value <= maximum:
        raise ValueError('Workspace budget is outside the supported bounds')
    return value


def unique_paths(paths):
    names = {relative_path(path) for path in paths}
    if len(names) != len(paths) or any(str(parent) in names for name in names for parent in PurePosixPath(name).parents):
        raise ValueError('Workspace paths duplicate or overlap a parent file')
    return names


def _object(value, keys):
    if not isinstance(value, dict) or set(value) != set(keys):
        raise ValueError('Invalid workspace contract fields')


def output_contract(value):
    _object(value, {'version', 'required_paths', 'allow_extra_files', 'max_files', 'max_total_bytes', 'max_file_bytes'})
    if type(value['version']) is not int or value['version'] != 1 or type(value['allow_extra_files']) is not bool:
        raise ValueError('Invalid workspace output contract version')
    bounded_int(value['max_files'], 1, MAX_FILES)
    bounded_int(value['max_total_bytes'], 1, MAX_BYTES)
    bounded_int(value['max_file_bytes'], 1, value['max_total_bytes'])
    paths = value['required_paths']
    if not isinstance(paths, list) or not 1 <= len(paths) <= value['max_files']:
        raise ValueError('Too many required workspace output paths')
    unique_paths(paths)
    return value


def workspace_spec(spec):
    _object(spec, {'version', 'backend', 'memory_ids', 'terminal', 'workspace', 'budgets'})
    if (type(spec['version']) is not int or spec['version'] != 2
            or spec['backend'] not in {'ollama-local-workspace', 'ollama-cloud-workspace'}):
        raise ValueError('Invalid scoped workspace execution version')
    workspace = spec['workspace']
    _object(workspace, {'version', 'inputs', 'input_manifest_sha256', 'output_contract'})
    if type(workspace['version']) is not int or workspace['version'] != 1:
        raise ValueError('Invalid workspace version')
    sha256(workspace['input_manifest_sha256'])
    output_contract(workspace['output_contract'])
    inputs = workspace['inputs']
    if not isinstance(inputs, list) or len(inputs) > MAX_FILES:
        raise ValueError('Workspace inputs exceed the supported count')
    paths = []
    for item in inputs:
        _object(item, {'delivery_id', 'source_path', 'path'})
        identifier(item['delivery_id'])
        relative_path(item['source_path'])
        paths.append(relative_path(item['path']))
    unique_paths(paths)
    _object(spec['budgets'], {'max_output_tokens', 'run_seconds'})
    bounded_int(spec['budgets']['max_output_tokens'], 128, 8192)
    bounded_int(spec['budgets']['run_seconds'], 5, 100)
    return spec


def file_bytes(row, maximum=MAX_BYTES):
    relative_path(row['path'])
    bounded_int(row['size_bytes'], 0, maximum)
    sha256(row['sha256'])
    encoded = row['content_base64']
    if not isinstance(encoded, str) or len(encoded) > 4 * ((maximum + 2) // 3):
        raise ValueError('Workspace file encoding exceeds its bound')
    data = base64.b64decode(encoded, validate=True)
    if len(data) != row['size_bytes'] or hashlib.sha256(data).hexdigest() != row['sha256']:
        raise ValueError('Workspace file bytes do not match their manifest')
    return data


def prepared_workspace(value, spec):
    _object(value, {'version', 'input_manifest', 'input_manifest_sha256', 'files', 'output_contract'})
    workspace = spec['workspace']
    if type(value['version']) is not int or value['version'] != 1:
        raise ValueError('Invalid prepared workspace version')
    manifest = value['input_manifest']
    _object(manifest, {'version', 'files'})
    if type(manifest['version']) is not int or manifest['version'] != 1:
        raise ValueError('Invalid input manifest version')
    rows = value['files']
    if not isinstance(rows, list) or len(rows) != len(workspace['inputs']):
        raise ValueError('Prepared workspace inputs differ from the plan')
    metadata, total = [], 0
    for row in rows:
        _object(row, {'delivery_id', 'source_path', 'path', 'artifact_id', 'sha256', 'size_bytes', 'content_base64'})
        identifier(row['artifact_id'])
        metadata.append({key: val for key, val in row.items() if key != 'content_base64'})
        total += len(file_bytes(row))
    selectors = [{key: row[key] for key in ('delivery_id', 'source_path', 'path')} for row in rows]
    if (total > MAX_BYTES or selectors != workspace['inputs'] or metadata != manifest['files']
            or digest(manifest) != value['input_manifest_sha256']
            or value['input_manifest_sha256'] != workspace['input_manifest_sha256']
            or value['output_contract'] != workspace['output_contract']):
        raise ValueError('Prepared workspace manifest differs from the frozen plan')
    return value


def output_manifest(files, prepared, worker_completed):
    contract = prepared['output_contract']
    paths = unique_paths([row['path'] for row in files])
    if (len(paths) != len(files) or len(files) > contract['max_files']
            or sum(len(file_bytes(row, contract['max_file_bytes'])) for row in files) > contract['max_total_bytes']):
        raise ValueError('Workspace outbox exceeds its contract')
    required = set(contract['required_paths'])
    if not contract['allow_extra_files'] and paths - required:
        raise ValueError('Workspace outbox contains undeclared files')
    status = 'completed' if worker_completed and paths and required <= paths else 'partial'
    return {'version': 1, 'status': status, 'input_manifest_sha256': prepared['input_manifest_sha256'],
            'output_contract_sha256': digest(contract), 'files': sorted(files, key=lambda row: row['path'])}
