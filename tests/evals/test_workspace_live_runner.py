"""The real pilot must preserve observed capabilities, private grading and honest failures."""

import copy
import json

import pytest

from evals.workspace_handoff.fixtures import FILE_TOOLS, SPECIALISTS, SPEC
from evals.workspace_handoff_live import plan, results, setup


def declaration():
    return {'models': [{'model': name, 'capabilities': {'supports_tools': True, 'supports_reasoning': index < 2,
            'context_window': 16384}} for index, name in enumerate(plan.MODELS)],
        'source': {'commit': 'declared'}, 'private_marker': plan.PRIVATE_MARKER, 'private_cases': plan.CASES,
        'profiles': [['file'], ['terminal'], ['file', 'terminal']], 'iterations': [6, 8, 8],
        'budgets': {'max_output_tokens': 4096, 'run_seconds': 100},
        'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/fixture.sock'}


def test_live_configuration_and_leader_never_supply_scripted_child(tmp_path, monkeypatch):
    import nara_yaml
    monkeypatch.setenv('NARA_HOME', str(tmp_path))
    monkeypatch.setenv('HOME', str(tmp_path))
    declared = declaration()
    setup.configure_live(tmp_path, 'http://127.0.0.1:12345/v1', declared)
    config = nara_yaml.safe_load((tmp_path / 'config.yaml').read_text())
    settings = config['delegation']['backends']['nara-measured']
    assert [row['model'] for row in settings['routes']] == plan.MODELS
    assert [row['capabilities'] for row in settings['routes']] == [row['capabilities'] for row in declared['models']]
    assert settings['scoped_workspace']['budgets'] == declared['budgets']
    profiles = config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles']
    assert [profiles['legiao:' + name]['max_iterations'] for name in SPECIALISTS] == [6, 8, 8]
    assert json.loads((tmp_path / 'private-oracle.json').read_text())['cases'] == plan.CASES
    leader = setup.Leader()
    leader.begin(setup.prepared_task(0, None), 'native-call')
    native = leader.reply({'model': 'workspace-leader'})
    assert native['tool_calls'][0]['function']['name'] == 'delegate_task'
    for model in plan.MODELS:
        with pytest.raises(ValueError, match='cannot answer a child'):
            leader.reply({'model': model})
    for index in range(3):
        prepared = setup.prepared_task(index, {'delivery_id': 'sealed'})
        assert plan.PRIVATE_MARKER not in json.dumps(prepared)
        assert plan.CASES[0]['csv'] not in json.dumps(prepared)
    assert json.loads((tmp_path / 'private-oracle.json').read_text())['spec'] == SPEC


def complete_report(declared):
    profiles = [FILE_TOOLS, {'terminal'}, FILE_TOOLS | {'terminal'}]
    return {'source_before': declared['source'], 'source_after': declared['source'], 'models_before': declared['models'],
        'http': [{'path': '/v1/chat/completions', 'status': 200, 'request': json.dumps({'model': model,
            'tools': [{'function': {'name': tool}} for tool in tools]})} for model, tools in zip(plan.MODELS, profiles)],
        'execution_hooks': [{'phase': 'stop', 'execution': {'route': {'attempts': [{'status': 'response', 'response_model': model}]}}} for model in plan.MODELS],
        'steps': [{'delivery': {'status': 'completed'}}] * 3,
        'proofs': [{'result': {'score': score}} for score in [1, 0, 0]], 'remaining_containers': 0}


def test_quality_failure_is_complete_observation_but_transport_failure_is_inconclusive():
    declared = declaration()
    report = complete_report(declared)
    report['http'].append({'path': '/api/v1/models', 'status': 404, 'request': ''})
    classified = results.classify(report, declared)
    assert classified['metadata_statuses'][0]['status'] == 404
    assert classified['status'] == 'completed_observation'
    assert classified['scores'] == [1, 0, 0] and not classified['quality_all_passed']
    broken = copy.deepcopy(report)
    broken['http'][1]['transport_error'] = 'TimeoutError'
    classified = results.classify(broken, declared)
    assert classified['status'] == 'inconclusive'
    assert classified['scores'] == [1, 0, 0] and not classified['learned_allocation_claimed']
    leaked = copy.deepcopy(report)
    leaked['http'][0]['request'] += plan.PRIVATE_MARKER
    assert not results.classify(leaked, declared)['checks']['private_context_not_forwarded']


def test_supervisor_refuses_unpassed_constructor_without_consuming_attempt(tmp_path, monkeypatch):
    from evals.workspace_handoff_live import run
    declared = declaration()
    (tmp_path / 'plan.json').write_text(json.dumps(declared))
    (tmp_path / 'preflight.json').write_text(json.dumps({'source': declared['source'], 'passed': False}))
    monkeypatch.setattr(run, 'source_identity', lambda: declared['source'])
    with pytest.raises(ValueError, match='preflight must pass'):
        run.supervise(tmp_path)
    assert not (tmp_path / 'started.json').exists()
