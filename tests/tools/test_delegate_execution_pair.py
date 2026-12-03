"""Paired native workers share durable inputs, not grants or inference receipts."""

import copy
import hashlib
import sqlite3
from contextlib import closing
import threading

import pytest

from tests.tools.test_routed_scoped_workers import dispatch as routed_dispatch


dispatch = routed_dispatch


def paired(dispatch):
    invoke, parent, routes, config, probes, tasks, store = dispatch
    routes[1]['scoped_execution'] = copy.deepcopy(routes[0]['scoped_execution'])
    tasks[1]['goal'] = tasks[0]['goal']
    for index, role in enumerate(('control', 'challenger')):
        routes[index]['execution_pair'] = {'version': 1, 'id': 'comparison', 'role': role,
            'source_task_index': 0, 'original_context_sha256': hashlib.sha256(b'original context').hexdigest()}
    return invoke, parent, routes, config, probes, tasks, store


def receipt(broker, grant):
    item = broker.read(grant, 'record-0')
    return {'status': 'completed', 'summary': item['content'], 'worker_id': grant.worker_id, 'api_calls': 1,
            'read_evidence': {'record-0': hashlib.sha256(item['content'].encode()).hexdigest()}}


def test_pair_same_snapshot_independent_grants_and_replay(dispatch, monkeypatch):
    invoke, _parent, _routes, _config, probes, _tasks, store = paired(dispatch)
    calls, events = [], []
    barrier = threading.Barrier(2)
    monkeypatch.setattr('nara_cli.lifecycle.has_hook', lambda name: name == 'subagent_execution')
    monkeypatch.setattr('nara_cli.lifecycle.invoke_hook', lambda name, **kw: events.append(kw) if name == 'subagent_execution' else None)
    def run(broker, grant, model, steps, terminal, port, *, instructions):
        barrier.wait(timeout=10)
        calls.append((grant.worker_id, model, instructions, steps))
        return receipt(broker, grant)
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', run)
    first = invoke()['results']
    assert [row['task_index'] for row in first] == [0, 1]
    assert [row['execution_pair']['role'] for row in first] == ['control', 'challenger']
    assert all(row['execution_pair']['source_task_index'] == 0 and row['summary'] == 'content-0' for row in first)
    assert len({row[0] for row in calls}) == 2
    assert {row[1] for row in calls} == {'fixture-0', 'fixture-1'}
    assert len({row['execution_pair']['snapshot_sha256'] for row in first}) == 1
    assert len({row['execution_pair']['execution_budget_sha256'] for row in first}) == 1
    assert len(events) == 4 and all(event['execution']['execution_pair'] for event in events)
    replay = invoke()['results']
    assert all(row['replayed'] and row['new_api_calls'] == 0 for row in replay)
    assert len(calls) == len(probes) == 2 and len(events) == 4
    store.reject('record-0')
    assert 'unavailable' in invoke()['error']
    assert len(calls) == len(probes) == 2


@pytest.mark.parametrize("revoke", [False, True, "alter"])
def test_pair_snapshot_does_not_drift_between_workers_and_uncertain_never_restarts(dispatch, monkeypatch, revoke):
    invoke, _parent, _routes, _config, probes, _tasks, store = paired(dispatch)
    barrier, changed = threading.Barrier(2), threading.Event()
    calls = []
    def run(broker, grant, model, *args, **kwargs):
        calls.append(model)
        if model == 'fixture-0':
            if revoke == 'alter':
                with closing(sqlite3.connect(store.path)) as db, db:
                    db.execute("UPDATE memories SET content='changed' WHERE memory_id='record-0'")
            elif revoke:
                store.reject('record-0')
            changed.set()
        assert changed.wait(timeout=10)
        barrier.wait(timeout=10)
        expected = {'error': 'unavailable'} if revoke else {'memory_id': 'record-0', 'content': 'content-0'}
        assert broker.read(grant, 'record-0') == expected
        raise RuntimeError('receipt lost after inference admission')
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', run)
    rows = invoke()['results']
    assert all(row['status'] == 'indeterminate' and row['execution_pair'] for row in rows)
    replay = invoke()
    if revoke:
        assert ('changed' if revoke == 'alter' else 'unavailable') in replay['error']
    else:
        assert all(row['status'] == 'indeterminate' and row['new_api_calls'] == 0 for row in replay['results'])
    assert len(calls) == len(probes) == 2


@pytest.mark.parametrize('mismatch', ['goal', 'context', 'memory', 'steps', 'tools', 'role', 'index', 'missing', 'conventional'])
def test_pair_mismatch_refused_before_any_probe_or_worker(dispatch, monkeypatch, mismatch):
    invoke, _parent, routes, _config, probes, tasks, _store = paired(dispatch)
    changes = {
        'goal': lambda: tasks[1].update(goal='another task'),
        'context': lambda: routes[1]['execution_pair'].update(original_context_sha256='b' * 64),
        'memory': lambda: routes[1]['scoped_execution'].update(memory_ids=['record-1']),
        'steps': lambda: routes[1]['worker_profile'].update(max_iterations=2),
        'tools': lambda: routes[1]['worker_profile'].update(toolsets=['file']),
        'role': lambda: routes[1]['execution_pair'].update(role='control'),
        'index': lambda: routes[1]['execution_pair'].update(source_task_index=1),
        'missing': lambda: routes[1].pop('execution_pair'),
        'conventional': lambda: routes[1].pop('scoped_execution'),
    }
    changes[mismatch]()
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', lambda *a, **kw: pytest.fail('refused pair executed'))
    result = invoke()
    assert result.get('error') and result.get('worker_api_calls') == 0
    assert not probes


@pytest.mark.parametrize('unavailable', ['session_budget', 'model'])
def test_additional_worker_failure_preserves_original_and_is_durable(dispatch, monkeypatch, unavailable):
    invoke, _parent, _routes, config, probes, _tasks, _store = paired(dispatch)
    calls = []
    if unavailable == 'session_budget':
        config['oneshot_max_children'] = 1
    else:
        def probe(model, **kwargs):
            probes.append(model)
            if model == 'fixture-1':
                raise ValueError('challenger endpoint unavailable')
        monkeypatch.setattr('tools.delegate_memory_reader._verify_model', probe)
    def run(broker, grant, model, *args, **kwargs):
        calls.append(model)
        return receipt(broker, grant)
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', run)
    rows = invoke()['results']
    assert rows[0]['task_index'] == 0 and rows[0]['status'] == 'completed'
    assert rows[1]['task_index'] == 1 and rows[1]['status'] == 'skipped' and rows[1]['api_calls'] == 0
    assert rows[1]['execution_pair']['role'] == 'challenger'
    assert calls == ['fixture-0']
    count = len(probes)
    replay = invoke()['results']
    assert all(row['replayed'] and row['new_api_calls'] == 0 for row in replay)
    assert calls == ['fixture-0'] and len(probes) == count


def test_expanded_pair_respects_single_concurrency_slot(dispatch, monkeypatch):
    invoke, _parent, _routes, config, _probes, _tasks, _store = paired(dispatch)
    config['max_concurrent_children'] = 1
    active = threading.Lock()
    calls = []
    def run(broker, grant, model, *args, **kwargs):
        assert active.acquire(blocking=False)
        try:
            calls.append(model)
            return receipt(broker, grant)
        finally:
            active.release()
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', run)
    rows = invoke()['results']
    assert [row['status'] for row in rows] == ['completed', 'completed']
    assert calls == ['fixture-0', 'fixture-1']


@pytest.mark.parametrize('forged', [False, True])
def test_normal_batch_count_and_model_metadata_cannot_authorize_expansion(dispatch, forged):
    invoke, _parent, routes, config, probes, tasks, _store = dispatch
    config['max_concurrent_children'] = 1
    if forged:
        tasks[1]['execution_pair'] = {'version': 1, 'role': 'challenger'}
    else:
        for route in routes:
            route.pop('scoped_execution')
    result = invoke()
    assert result.get('error') and 'results' not in result
    assert not probes


def test_paired_short_single_goal_remains_a_single_original_task(dispatch, monkeypatch):
    invoke, _parent, _routes, _config, _probes, tasks, _store = paired(dispatch)
    for task in tasks:
        task['goal'] = 'Calcule'
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker',
                        lambda broker, grant, *a, **kw: receipt(broker, grant))
    rows = invoke()['results']
    assert [row['status'] for row in rows] == ['completed', 'completed']


@pytest.mark.parametrize('goal', ['Calcule', 'TODO', 'Implement <feature_name>'])
def test_ordinary_multi_task_quality_rules_remain_enforced(dispatch, goal):
    invoke, _parent, routes, _config, probes, tasks, _store = dispatch
    for task, route in zip(tasks, routes):
        task['goal'] = goal
        route.pop('scoped_execution')
    result = invoke()
    assert result.get('error') and 'results' not in result
    assert not probes


@pytest.mark.parametrize('goal', ['TODO', 'Implement <feature_name>'])
def test_pair_cannot_bypass_placeholder_or_template_validation(dispatch, goal):
    invoke, _parent, _routes, _config, probes, tasks, _store = paired(dispatch)
    for task in tasks:
        task['goal'] = goal
    result = invoke()
    assert result.get('error') and 'results' not in result
    assert not probes


def test_cloud_admission_checks_exact_catalog_model_without_exposing_key(monkeypatch):
    import io
    import urllib.request
    from tools.delegate_execution_pair import _verify_cloud_model

    monkeypatch.setattr('agent.secret_scope.get_secret_str',
                        lambda name, default='': 'synthetic-private-key' if name == 'OLLAMA_API_KEY' else default)
    seen = []
    def catalog(request, timeout):
        seen.append((request.full_url, request.get_header('Authorization'), timeout))
        return io.BytesIO(b'{"data":[{"id":"glm-5.3-flash"}]}')
    monkeypatch.setattr(urllib.request, 'urlopen', catalog)
    _verify_cloud_model('glm-5.3-flash:cloud')
    with pytest.raises(ValueError, match='unavailable'):
        _verify_cloud_model('different:cloud')
    assert seen == [('https://ollama.com/v1/models', 'Bearer synthetic-private-key', 8)] * 2
