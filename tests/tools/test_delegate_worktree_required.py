"""An explicitly requested worker worktree must never downgrade to shared cwd."""

from types import SimpleNamespace

import pytest

from tools import delegate_tool, subagent_worktree
from tools import delegate_tool_child_run as child_run


def test_requested_isolation_rejects_nonlocal_backend(monkeypatch):
    monkeypatch.setattr(delegate_tool, '_get_worktree_isolation', lambda: True)
    monkeypatch.setattr(subagent_worktree, 'local_backend_active', lambda: False)
    with pytest.raises(RuntimeError, match='terminal backend is not local'):
        child_run._create_isolated_worktree(SimpleNamespace(), None, 'child-1')


def test_requested_isolation_rejects_missing_worktree(monkeypatch):
    monkeypatch.setattr(delegate_tool, '_get_worktree_isolation', lambda: True)
    monkeypatch.setattr(subagent_worktree, 'local_backend_active', lambda: True)
    monkeypatch.setattr(subagent_worktree, 'create_subagent_worktree', lambda *_args, **_kwargs: None)
    with pytest.raises(RuntimeError, match='no isolated worktree'):
        child_run._create_isolated_worktree(SimpleNamespace(), None, 'child-1')


def test_unavailable_isolation_stops_child_before_model_call(monkeypatch):
    class Child:
        tool_progress_callback = None
        session_id = 'child-session'

        def run_conversation(self, *_args, **_kwargs):
            raise AssertionError('model was called without the required worktree')

    class Heartbeat:
        def start(self):
            pass

    monkeypatch.setattr(delegate_tool, '_lease_child_credential', lambda *_: (None, None))
    monkeypatch.setattr(delegate_tool, '_start_heartbeat', lambda *_: Heartbeat())
    monkeypatch.setattr(delegate_tool, '_register_child', lambda *_args, **_kwargs: None)
    monkeypatch.setattr(child_run._ChildRun, 'cleanup', lambda *_args, **_kwargs: None)

    def unavailable(*_args, **_kwargs):
        raise RuntimeError('Worktree isolation requested but no isolated worktree was created')

    monkeypatch.setattr(child_run, '_create_isolated_worktree', unavailable)
    entry = delegate_tool._run_single_child(
        task_index=0, goal='write an owned file', child=Child(),
        parent_agent=SimpleNamespace(_current_task_id=None),
    )
    assert entry['status'] == 'error'
    assert 'no isolated worktree' in entry['error']
