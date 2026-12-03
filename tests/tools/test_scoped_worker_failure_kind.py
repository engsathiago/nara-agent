"""Failed scoped workers expose a bounded diagnostic without their exception text."""

import json
import os
import time

import pytest

from tools.delegate_scoped_terminal import _failure_kind, ScopedWorkerFailed, run_terminal_worker
from tools.delegate_scoped_terminal_worker import _record_failure


@pytest.mark.parametrize('exc,expected', [
    (TimeoutError('private timeout detail'), 'timeout'),
    (RuntimeError('private worker detail'), 'worker_failed'),
])
def test_child_failure_marker_contains_only_a_safe_kind(tmp_path, monkeypatch, exc, expected):
    monkeypatch.chdir(tmp_path)
    _record_failure('task-one', exc)
    marker = tmp_path / 'failure.json'
    assert json.loads(marker.read_text()) == {'task_id': 'task-one', 'kind': expected}
    assert 'private' not in marker.read_text()
    assert _failure_kind(marker, 'task-one') == expected
    assert _failure_kind(marker, 'other-task') == 'worker_failed'


@pytest.mark.platforms('macos', 'linux')
def test_supervisor_reads_child_failure_kind_without_exposing_stderr(tmp_path, monkeypatch):
    from tools import delegate_scoped_terminal as terminal

    child = tmp_path / 'delegate_scoped_terminal_worker.py'
    child.write_text("""import json,sys
sys.stdin.buffer.read()
print('private provider response', file=sys.stderr)
open('failure.json','w').write(json.dumps({'task_id':'scoped-one','kind':'rate_limit'}))
sys.exit(1)
""")
    monkeypatch.setattr(terminal, '__file__', str(tmp_path / 'delegate_scoped_terminal.py'))
    monkeypatch.setattr(terminal, '_environment', lambda *_: {'PATH': os.defpath})
    monkeypatch.setattr(terminal, '_cleanup', lambda *_: None)
    monkeypatch.setattr('tools.environments.docker.find_docker', lambda: '/usr/bin/true')

    class Broker:
        def require_active(self, _grant):
            return None

    class Grant:
        expires = time.monotonic() + 5

    with pytest.raises(ScopedWorkerFailed) as raised:
        terminal._supervise(tmp_path, {'task_id': 'scoped-one'}, {}, Broker(), Grant())
    assert raised.value.kind == 'rate_limit'
    assert 'private provider response' not in str(raised.value)


@pytest.mark.platforms('macos', 'linux')
def test_scoped_failure_receipt_keeps_unknown_usage_and_no_private_error(tmp_path, monkeypatch):
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from tools.delegate_memory_reader import MemoryBroker

    monkeypatch.setenv('NARA_HOME', str(tmp_path))
    store = TemporalMemoryStore(tmp_path / 'memories/nara-temporal.db')
    store.add('secret context', memory_id='one', layer='semantic', source_type='fixture',
              source_ref='fixture', status='active')
    broker = MemoryBroker(tmp_path)
    grant = broker.issue('session', 'private task', ['one'])

    def failed(*_args, **_kwargs):
        raise ScopedWorkerFailed('connection')

    monkeypatch.setattr('tools.delegate_scoped_terminal._supervise', failed)
    receipt = run_terminal_worker(broker, grant, 'fixture', 2,
        {'image': 'python@sha256:' + '0' * 64, 'docker_host': 'unix:///fixture'}, 11434)
    assert receipt['status'] == 'error' and receipt['failure_kind'] == 'connection'
    assert receipt['api_calls'] is None and receipt['inference_status'] == 'unknown'
    assert 'private' not in json.dumps(receipt) and grant not in broker.active
