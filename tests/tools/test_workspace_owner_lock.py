"""An OS-owned workspace lock excludes live supervisors and releases on owner death."""

import multiprocessing
from pathlib import Path

import pytest

from tools.delegate_memory_journal import WorkerJournal


def _hold(directory, ready):
    journal = WorkerJournal(Path(directory), 'session', 'call', [('goal', [])], 'fixture', 2)
    with journal.workspace_lock(0) as owned:
        ready.send(owned)
        ready.recv()


@pytest.mark.platforms('macos', 'linux')
def test_workspace_lock_is_released_by_kernel_after_owner_termination(tmp_path):
    context = multiprocessing.get_context('spawn')
    parent, child = context.Pipe()
    process = context.Process(target=_hold, args=(str(tmp_path), child))
    process.start()
    child.close()
    try:
        assert parent.poll(10) and parent.recv() is True
        journal = WorkerJournal(tmp_path, 'session', 'call', [('goal', [])], 'fixture', 2)
        with journal.workspace_lock(0) as owned:
            assert owned is False
        process.terminate()
        process.join(timeout=10)
        assert not process.is_alive()
        with journal.workspace_lock(0) as owned:
            assert owned is True
    finally:
        if process.is_alive():
            process.kill()
            process.join(timeout=5)
        parent.close()
