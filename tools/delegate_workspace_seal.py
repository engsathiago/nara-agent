"""Host-side, bounded Docker archive sealing. No untrusted tar is extracted on the host."""

import base64
import hashlib
import io
import json
import os
import re
import selectors
import subprocess
import tarfile
import time

from tools.delegate_workspace_contract import output_manifest, relative_path, unique_paths


def docker_output(executable, env, arguments, maximum, active, timeout=8):
    deadline = time.monotonic() + timeout
    proc = subprocess.Popen([executable, *arguments], env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    data = bytearray()
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ)
            while True:
                active()
                if time.monotonic() >= deadline:
                    raise TimeoutError('Workspace Docker operation exceeded its deadline')
                if not selector.select(timeout=0.1):
                    continue
                chunk = os.read(proc.stdout.fileno(), min(65536, maximum + 1 - len(data)))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > maximum:
                    raise ValueError('Workspace Docker reply exceeds its bound')
        if proc.wait(timeout=max(0.01, deadline - time.monotonic())):
            raise RuntimeError('Workspace Docker operation failed')
        active()
        return bytes(data)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=2)
        proc.stdout.close()


def _identity(executable, env, cid, request, active, paused):
    state = json.loads(docker_output(executable, env, ['inspect', cid], 262144, active))[0]
    if (state['Id'] != cid or state['Config']['Image'] != request['image']
            or state['Config']['Labels'].get('nara-task-id') != request['task_id']
            or state['Config']['Labels'].get('nara-agent') != '1'
            or state['State']['Paused'] is not paused or not state['State']['Running']
            or state['HostConfig']['NetworkMode'] != 'none' or state['HostConfig']['Privileged']
            or state['HostConfig']['Binds'] or any(row['Type'] != 'tmpfs' for row in state['Mounts'])):
        raise ValueError('Workspace container identity or isolation changed before sealing')


def archive_files(data, contract):
    files, seen = [], set()
    total = 0
    with tarfile.open(fileobj=io.BytesIO(data), mode='r:') as archive:
        for count, member in enumerate(archive):
            name = member.name.removeprefix('./').rstrip('/')
            if count >= 256 or name in seen:
                raise ValueError('Workspace archive contains duplicate or excessive entries')
            seen.add(name)
            if member.issparse() or not (member.isdir() or member.isfile()):
                raise ValueError('Workspace archive contains a link or special entry')
            if name == 'outbox' and member.isdir():
                continue
            if not name.startswith('outbox/'):
                raise ValueError('Workspace archive escapes its outbox')
            path = relative_path(name[len('outbox/'):])
            if member.isdir():
                continue
            if member.size > contract['max_file_bytes'] or member.size < 0:
                raise ValueError('Workspace archive file exceeds its bound')
            total += member.size
            if total > contract['max_total_bytes'] or len(files) >= contract['max_files']:
                raise ValueError('Workspace archive exceeds its output budget')
            with archive.extractfile(member) as source:
                content = source.read(member.size + 1)
            if len(content) != member.size:
                raise ValueError('Workspace archive file is incomplete')
            files.append({'path': path, 'sha256': hashlib.sha256(content).hexdigest(),
                          'size_bytes': len(content), 'content_base64': base64.b64encode(content).decode('ascii')})
    unique_paths([row['path'] for row in files])
    return files


def seal_outbox(executable, env, request, result, active):
    cid = result.get('container_id')
    if not isinstance(cid, str) or not re.fullmatch('[0-9a-f]{64}', cid):
        raise ValueError('Workspace result has no original container identity')
    prepared = request['workspace']
    _identity(executable, env, cid, request, active, False)
    docker_output(executable, env, ['pause', cid], 4096, active)
    _identity(executable, env, cid, request, active, True)
    maximum = prepared['output_contract']['max_total_bytes'] + 262144
    data = docker_output(executable, env, ['cp', cid + ':/opt/nara-worker/outbox', '-'], maximum, active)
    _identity(executable, env, cid, request, active, True)
    return output_manifest(archive_files(data, prepared['output_contract']), prepared, result.get('status') == 'completed')
