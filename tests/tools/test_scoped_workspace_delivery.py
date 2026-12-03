"""Native routed workspaces recover a sealed delivery without spending another worker run."""

import base64
import copy
import hashlib
import json
from pathlib import Path
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from agent.execution_evidence import digest
from tests.tools import test_routed_scoped_workers

dispatch = test_routed_scoped_workers.dispatch


class WorkspaceProvider(test_routed_scoped_workers.Routes):
    def __init__(self, routes):
        super().__init__(routes)
        self.commit_calls = []
        self.saved = {}
        self.fail_commit = False
        self.revoked = False

    def prepare_workspace(self, request, config):
        if self.revoked:
            raise ValueError('Fixture input authorization revoked')
        assert request['execution'] == self.routes[0]['scoped_execution']
        spec = request['execution']['workspace']
        return {'version': 1, 'input_manifest': {'version': 1, 'files': []},
                'input_manifest_sha256': spec['input_manifest_sha256'], 'files': [],
                'output_contract': spec['output_contract']}

    def commit_workspace_delivery(self, request, config):
        self.commit_calls.append(copy.deepcopy(request))
        manifest, actor = request['manifest'], request['identity']
        rows = [{**{key: row[key] for key in ('path', 'sha256', 'size_bytes')}, 'artifact_id': 'sha256:' + row['sha256']}
                for row in manifest['files']]
        prepared = self.prepare_workspace(request, config)
        stored = {'version': 1, 'delivery_id': digest(actor), 'identity': actor,
                  'plan_sha256': request['plan_sha256'], 'status': manifest['status'],
                  'input_manifest': prepared['input_manifest'], 'input_manifest_sha256': manifest['input_manifest_sha256'],
                  'output_contract': prepared['output_contract'], 'output_contract_sha256': manifest['output_contract_sha256'],
                  'files': rows}
        receipt = {'version': 1, 'delivery_id': digest(actor), 'identity': actor, 'status': manifest['status'],
                   'manifest_sha256': digest(stored), 'manifest_artifact_id': 'sha256:' + digest(stored),
                   'files': rows, 'input_delivery_ids': []}
        self.saved.setdefault(digest(actor), receipt)
        assert self.saved[digest(actor)] == receipt
        if self.fail_commit:
            self.fail_commit = False
            raise RuntimeError('Fixture reply lost after store commit')
        return receipt


@pytest.fixture
def workspace(dispatch, monkeypatch):
    from nara_cli import lifecycle
    invoke, parent, routes, config, probes, tasks, _store = dispatch
    spec = {'version': 2, 'backend': 'ollama-local-workspace', 'memory_ids': [],
            'terminal': routes[0]['scoped_execution']['terminal'],
            'workspace': {'version': 1, 'inputs': [], 'input_manifest_sha256': digest({'version': 1, 'files': []}),
                          'output_contract': {'version': 1, 'required_paths': ['result.bin'], 'allow_extra_files': False,
                                              'max_files': 1, 'max_total_bytes': 4096, 'max_file_bytes': 4096}},
            'budgets': {'max_output_tokens': 1024, 'run_seconds': 20}}
    routes[0]['scoped_execution'] = spec
    provider = WorkspaceProvider(routes)
    original_hook = lifecycle.invoke_hook
    def acknowledge(name, **kwargs):
        responses = original_hook(name, **kwargs)
        if name == 'subagent_execution' and kwargs.get('phase') == 'stop':
            responses.append({'workspace_observation_ack': {'version': 1, 'execution_sha256': digest(kwargs['execution'])}})
        return responses
    monkeypatch.setattr(lifecycle, 'invoke_hook', acknowledge)
    monkeypatch.setattr('tools.delegate_tool_routes._active_provider', lambda _: provider)
    calls = []
    def run(broker, grant, *args, workspace, seal, **kwargs):
        from tools.delegate_workspace_contract import output_manifest
        calls.append(grant.worker_id)
        content = b'actual artifact bytes\x00' * 40
        rows = [{'path': 'result.bin', 'sha256': hashlib.sha256(content).hexdigest(), 'size_bytes': len(content),
                 'content_base64': base64.b64encode(content).decode()}]
        result = {'status': 'completed', 'worker_id': grant.worker_id, 'summary': 'summary is not the artifact',
                  'api_calls': 2, 'read_evidence': {}}
        seal(output_manifest(rows, workspace, True), result)
        broker.revoke(grant)
        return {**result, 'cleanup_status': 'confirmed'}
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', run)
    return lambda: invoke(work=tasks[:1]), provider, calls, probes, parent, config


def test_lost_commit_reply_replays_exact_sealed_artifact_not_the_worker(workspace):
    invoke, provider, calls, probes, _parent, _config = workspace
    provider.fail_commit = True
    first = invoke()['results'][0]
    assert first['status'] == 'indeterminate' and first['delivery_status'] == 'pending'
    assert len(provider.saved) == 1 and len(calls) == len(probes) == 1
    second = invoke()['results'][0]
    assert second['status'] == 'completed' and second['replayed'] and second['new_api_calls'] == 0
    assert second['workspace_delivery']['files'][0]['size_bytes'] == 880
    assert provider.commit_calls[0] == provider.commit_calls[1]
    assert len(calls) == len(probes) == 1
    provider.revoked = True
    third = invoke()['results'][0]
    assert third['status'] == 'indeterminate' and 'summary' not in third and third['new_api_calls'] == 0
    assert len(calls) == len(probes) == 1


def test_cloud_workspace_key_reaches_only_ephemeral_worker_request(workspace, monkeypatch, tmp_path):
    invoke, provider, calls, probes, _parent, _config = workspace
    route = provider.routes[0]
    route.update(provider='ollama-cloud', model='fixture:cloud', base_url='https://ollama.com/v1')
    route['scoped_execution']['backend'] = 'ollama-cloud-workspace'
    monkeypatch.setenv('OLLAMA_API_KEY', 'synthetic-private-key')
    admitted = []
    monkeypatch.setattr('tools.delegate_execution_pair._verify_cloud_model', lambda model: admitted.append(model))
    import tools.delegate_scoped_terminal as runtime
    original = runtime.run_terminal_worker
    connections = []
    def cloud(*args, model_connection, **kwargs):
        connections.append(model_connection)
        return original(*args, **kwargs)
    monkeypatch.setattr(runtime, 'run_terminal_worker', cloud)
    result = invoke()['results'][0]
    assert result['status'] == 'completed' and len(calls) == 1 and probes == []
    assert admitted == ['fixture:cloud']
    assert connections == [{'provider': 'ollama-cloud', 'base_url': 'https://ollama.com/v1',
                            'api_key': 'synthetic-private-key'}]
    assert 'synthetic-private-key' not in json.dumps(result)
    assert 'synthetic-private-key' not in json.dumps(provider.commit_calls)
    journal = Path(__import__('os').environ['NARA_HOME']) / 'state/scoped-workers/operations.db'
    assert b'synthetic-private-key' not in journal.read_bytes()
    replay = invoke()['results'][0]
    assert replay['replayed'] and replay['new_api_calls'] == 0
    assert len(connections) == 1


@pytest.mark.parametrize('invalid', ['credential_in_route', 'lookalike_host', 'missing_credential'])
def test_cloud_workspace_rejects_untrusted_routes_before_worker(workspace, monkeypatch, invalid):
    invoke, provider, calls, probes, _parent, _config = workspace
    route = provider.routes[0]
    route.update(provider='ollama-cloud', model='fixture:cloud', base_url='https://ollama.com/v1')
    route['scoped_execution']['backend'] = 'ollama-cloud-workspace'
    monkeypatch.setenv('OLLAMA_API_KEY', 'synthetic-private-key')
    if invalid == 'credential_in_route':
        route['api_key'] = 'synthetic-private-key'
    elif invalid == 'lookalike_host':
        route['base_url'] = 'https://ollama.com.attacker.test/v1'
    else:
        monkeypatch.delenv('OLLAMA_API_KEY')
    result = invoke()
    assert result.get('error') and not calls and not probes
    assert 'synthetic-private-key' not in json.dumps(result)


def test_cleanup_must_be_confirmed_before_artifacts_are_committed(workspace, monkeypatch):
    invoke, provider, calls, _probes, _parent, _config = workspace
    import tools.delegate_scoped_terminal as runtime
    original = runtime.run_terminal_worker
    def unknown(*args, **kwargs):
        return {**original(*args, **kwargs), 'cleanup_status': 'unknown'}
    monkeypatch.setattr(runtime, 'run_terminal_worker', unknown)
    first = invoke()['results'][0]
    assert first['status'] == 'indeterminate' and not provider.commit_calls
    recovered = []
    def cleanup(spool, journal, index):
        recovered.append(spool['request']['identity']['worker_id'])
        journal.confirm_workspace_cleanup(index)
    monkeypatch.setattr('tools.delegate_workspace_delivery._confirm_recovery_cleanup', cleanup)
    second = invoke()['results'][0]
    assert second['status'] == 'completed' and second['cleanup_status'] == 'confirmed'
    assert recovered == calls and len(calls) == 1 and len(provider.commit_calls) == 1


def test_concurrent_replay_cannot_recover_or_charge_a_live_workspace(workspace, monkeypatch):
    invoke, provider, calls, probes, _parent, _config = workspace
    import tools.delegate_scoped_terminal as runtime
    original = runtime.run_terminal_worker
    entered, release = threading.Event(), threading.Event()
    def live(*args, **kwargs):
        entered.set()
        assert release.wait(timeout=15)
        return original(*args, **kwargs)
    monkeypatch.setattr(runtime, 'run_terminal_worker', live)
    def forbidden(*args):
        pytest.fail('A concurrent caller tried to clean up an active owner')
    monkeypatch.setattr('tools.delegate_workspace_delivery._confirm_recovery_cleanup', forbidden)
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(invoke)
        try:
            assert entered.wait(timeout=10)
            replay = invoke()['results'][0]
            assert replay['status'] == 'in_progress' and replay['new_api_calls'] == 0
            assert len(probes) == 1 and not calls and not provider.commit_calls
        finally:
            release.set()
        assert future.result(timeout=15)['results'][0]['status'] == 'completed'
    assert len(calls) == len(probes) == len(provider.commit_calls) == 1


def test_recovery_after_committed_files_before_stop_reconciles_once(workspace, monkeypatch):
    from tools.delegate_workspace_events import WorkspaceEvents
    from nara_cli import lifecycle
    invoke, provider, calls, probes, _parent, _config = workspace
    original_prepare, original_hook = WorkspaceEvents.prepare, lifecycle.invoke_hook
    stops, crashed = [], []
    class LostSupervisor(BaseException):
        pass
    def prepare(self, phase, execution, metadata):
        if phase == 'stop' and not crashed:
            crashed.append(True)
            raise LostSupervisor()
        return original_prepare(self, phase, execution, metadata)
    def hook(name, **kwargs):
        if name == 'subagent_execution' and kwargs.get('phase') == 'stop':
            stops.append(copy.deepcopy(kwargs['execution']))
        return original_hook(name, **kwargs)
    monkeypatch.setattr(WorkspaceEvents, 'prepare', prepare)
    monkeypatch.setattr(lifecycle, 'invoke_hook', hook)
    with pytest.raises(LostSupervisor):
        invoke()
    assert len(provider.saved) == len(calls) == len(probes) == 1 and not stops
    recovered = invoke()['results'][0]
    assert recovered['status'] == 'completed' and recovered['new_api_calls'] == 0
    assert len(stops) == 1 and stops[0]['workspace_delivery'] == recovered['workspace_delivery']
    assert stops[0]['outcome']['duration_ms'] is None
    assert invoke()['results'][0]['status'] == 'completed'
    assert len(stops) == len(calls) == len(probes) == 1


def test_missing_consumer_ack_retains_exact_stop_for_idempotent_redelivery(workspace, monkeypatch):
    from nara_cli import lifecycle
    invoke, _provider, calls, probes, _parent, _config = workspace
    original_hook = lifecycle.invoke_hook
    observed, admitted = [], set()
    def lose_ack(name, **kwargs):
        responses = original_hook(name, **kwargs)
        if name == 'subagent_execution' and kwargs.get('phase') == 'stop':
            execution = copy.deepcopy(kwargs['execution'])
            observed.append(execution)
            admitted.add(digest(execution))
            if len(observed) == 1:
                return []  # Consumer persisted its event, but its reply never reached the host.
        return responses
    monkeypatch.setattr(lifecycle, 'invoke_hook', lose_ack)
    first = invoke()['results'][0]
    assert first['status'] == 'indeterminate' and first['delivery_status'] == 'pending_observation'
    replay = invoke()['results'][0]
    assert replay['status'] == 'completed' and replay['new_api_calls'] == 0
    assert len(observed) == 2 and observed[0] == observed[1] and len(admitted) == 1
    assert len(calls) == len(probes) == 1


def test_corrupted_spool_replay_reports_zero_new_calls_before_any_side_effect(workspace, monkeypatch):
    invoke, provider, calls, probes, parent, _config = workspace
    assert invoke()['results'][0]['status'] == 'completed'
    path = Path(parent._session_db.db_path).parent / 'state/scoped-workers/operations.db'
    with sqlite3.connect(path) as db:
        body, = db.execute('SELECT body FROM workspace_spools').fetchone()
        spool = json.loads(body)
        spool['sealed']['files'][0]['content_base64'] = 'Y29ycnVwdA=='
        db.execute('UPDATE workspace_spools SET body=?', (json.dumps(spool),))
    def forbidden(*args, **kwargs):
        pytest.fail('Corrupt evidence reached a callback, cleanup, recovery, or worker')
    monkeypatch.setattr(provider, 'prepare_workspace', forbidden)
    monkeypatch.setattr(provider, 'commit_workspace_delivery', forbidden)
    monkeypatch.setattr('tools.delegate_workspace_delivery.recover_workspace', forbidden)
    monkeypatch.setattr('tools.delegate_workspace_delivery._confirm_recovery_cleanup', forbidden)
    monkeypatch.setattr('tools.delegate_scoped_terminal.run_terminal_worker', forbidden)
    replay = invoke()['results'][0]
    assert replay['status'] == 'indeterminate' and replay['api_calls'] is None
    assert replay['new_api_calls'] == 0 and replay['replayed'] is True
    assert 'summary' not in replay and 'workspace_delivery' not in replay
    assert len(calls) == len(probes) == 1
