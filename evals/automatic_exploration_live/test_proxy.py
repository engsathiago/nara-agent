"""No-inference checks for the pilot's request accounting boundary."""

import json
import time

import pytest

from evals.automatic_exploration_live.proxy import Budget


def hook(worker, phase):
    return {'phase': phase, 'model': 'local', 'execution': {'identity': {'worker_id': worker}}}


def test_native_sequential_lifecycles_bound_both_per_worker_and_total(tmp_path):
    budget = Budget(['local'], tmp_path / 'wire.jsonl')
    body = json.dumps({'model': 'local'}).encode()
    for index in range(6):
        worker = str(index)
        budget.observe(hook(worker, 'start'))
        assert budget.admit('/v1/chat/completions', body) == (worker, None)
        assert budget.admit('/v1/chat/completions', body) == (worker, None)
        assert budget.admit('/v1/chat/completions', body) == (worker, 'experimental_chat_quota')
        budget.observe(hook(worker, 'stop'))
    budget.observe(hook('seventh', 'start'))
    assert budget.admit('/v1/chat/completions', body) == ('seventh', 'experimental_chat_quota')
    assert budget.total == 12 and set(budget.counts.values()) == {2}


def test_overlap_is_sticky_and_deadline_applies_to_metadata(tmp_path):
    budget = Budget(['local'], tmp_path / 'wire.jsonl')
    budget.observe(hook('one', 'start'))
    with pytest.raises(ValueError, match='sequential'):
        budget.observe(hook('two', 'start'))
    assert budget.admit('/v1/chat/completions', b'{"model":"local"}')[1] == 'overlapping_native_worker_starts'
    assert budget.total == 0
    expired = Budget(['local'], tmp_path / 'expired.jsonl')
    expired.deadline = time.monotonic() - 1
    assert expired.admit('/api/show', b'{"model":"local"}')[1] == 'experiment_deadline'
