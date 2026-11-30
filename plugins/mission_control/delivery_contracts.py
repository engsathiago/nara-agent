"""Bounded file manifests; a content digest is never a producer identity."""

import base64
import binascii
import hashlib
import re

from plugins.mission_control.specialist_bindings import canonical, digest


MAX_FILES = 20
MAX_BYTES = 1024 * 1024


def path(value):
    if (not isinstance(value, str) or not 1 <= len(value) <= 240 or value.startswith('/')
            or '\\' in value or any(ord(char) < 32 for char in value)
            or len(value.encode()) > 512 or len(value.split('/')) > 8
            or any(part in ('', '.', '..') or len(part.encode()) > 128 for part in value.split('/'))):
        raise ValueError('Workspace path must be a bounded relative file path')
    return value


def sha(value):
    if not isinstance(value, str) or re.fullmatch(r'[0-9a-f]{64}', value) is None:
        raise ValueError('Workspace digest must be SHA-256')
    return value


def distinct_paths(values):
    normalized = [path(value) for value in values]
    names = set(normalized)
    if len(names) != len(normalized) or any(
            '/'.join(name.split('/')[:index]) in names for name in names for index in range(1, len(name.split('/')))):
        raise ValueError('Workspace file paths overlap')
    return sorted(names)


def identity(value):
    fields = ('parent_session_id', 'tool_call_id', 'task_index', 'worker_id')
    if not isinstance(value, dict) or set(value) - {*fields, 'child_session_id'}:
        raise ValueError('Unknown workspace execution identity')
    if any(not isinstance(value.get(key), str) or not 1 <= len(value[key]) <= 1024
           for key in fields if key != 'task_index'):
        raise ValueError('Workspace execution identity is incomplete')
    if type(value.get('task_index')) is not int or not 0 <= value['task_index'] < 256:
        raise ValueError('Workspace task index is invalid')
    return {key: value[key] for key in fields}


def output_contract(value):
    fields = {'version', 'required_paths', 'allow_extra_files', 'max_files', 'max_total_bytes', 'max_file_bytes'}
    if not isinstance(value, dict) or set(value) != fields or type(value['version']) is not int or value['version'] != 1:
        raise ValueError('Unknown workspace output contract')
    for name, maximum in (('max_files', MAX_FILES), ('max_total_bytes', MAX_BYTES), ('max_file_bytes', MAX_BYTES)):
        if type(value[name]) is not int or not 1 <= value[name] <= maximum:
            raise ValueError('Workspace output limit is invalid')
    required = value['required_paths']
    if (not isinstance(required, list) or not 1 <= len(required) <= value['max_files']
            or len(distinct_paths(required)) != len(required)
            or type(value['allow_extra_files']) is not bool or value['max_file_bytes'] > value['max_total_bytes']):
        raise ValueError('Workspace output paths or limits are invalid')
    return {**value, 'required_paths': sorted(required)}


def selectors(value):
    if not isinstance(value, list) or len(value) > MAX_FILES:
        raise ValueError('Workspace input file limit exceeded')
    result = []
    for row in value:
        if not isinstance(row, dict) or set(row) != {'delivery_id', 'source_path', 'path'}:
            raise ValueError('Workspace inputs require a delivery and source path')
        result.append({'delivery_id': sha(row['delivery_id']), 'source_path': path(row['source_path']), 'path': path(row['path'])})
    distinct_paths([row['path'] for row in result])
    return sorted(result, key=lambda row: row['path'])


def decode_outputs(manifest, contract):
    fields = {'version', 'status', 'input_manifest_sha256', 'output_contract_sha256', 'files'}
    if not isinstance(manifest, dict) or set(manifest) != fields or type(manifest['version']) is not int or manifest['version'] != 1:
        raise ValueError('Unknown sealed workspace manifest')
    if manifest['status'] not in ('completed', 'partial'):
        raise ValueError('Workspace delivery status is invalid')
    sha(manifest['input_manifest_sha256'])
    if manifest['output_contract_sha256'] != digest(canonical(contract)):
        raise ValueError('Workspace output contract changed')
    files = manifest['files']
    if not isinstance(files, list) or len(files) > contract['max_files']:
        raise ValueError('Workspace output file count exceeded')
    decoded, total = {}, 0
    for item in files:
        if not isinstance(item, dict) or set(item) != {'path', 'sha256', 'size_bytes', 'content_base64'}:
            raise ValueError('Unknown workspace output file')
        name = path(item['path'])
        if name in decoded or type(item['size_bytes']) is not int or not 0 <= item['size_bytes'] <= contract['max_file_bytes']:
            raise ValueError('Duplicate or oversized workspace output')
        encoded = item['content_base64']
        if not isinstance(encoded, str) or len(encoded) > ((contract['max_file_bytes'] + 2) // 3) * 4:
            raise ValueError('Workspace transfer exceeds encoded limit')
        try:
            content = base64.b64decode(encoded, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise ValueError('Invalid workspace transfer encoding') from exc
        total += len(content)
        if (len(content) != item['size_bytes'] or total > contract['max_total_bytes']
                or hashlib.sha256(content).hexdigest() != sha(item['sha256'])):
            raise ValueError('Workspace output content failed verification')
        decoded[name] = content
    required = set(contract['required_paths'])
    distinct_paths(list(decoded))
    if (manifest['status'] == 'completed' and not required <= decoded.keys()
            or not contract['allow_extra_files'] and not decoded.keys() <= required):
        raise ValueError('Workspace output does not satisfy the frozen file contract')
    return decoded
