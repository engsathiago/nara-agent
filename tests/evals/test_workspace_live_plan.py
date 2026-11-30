"""The live pilot plan refuses simulated locality, weight aliases and stale source before inference."""

import json

import pytest

from evals.workspace_handoff_live import plan


def test_weight_identity_distinguishes_weights_from_alias_manifest(tmp_path):
    root = tmp_path / 'models'
    (root / 'blobs').mkdir(parents=True)
    layer = {'mediaType': 'application/vnd.ollama.image.model', 'digest': 'sha256:abcd', 'size': 7}
    (root / 'blobs/sha256-abcd').write_bytes(b'weights')
    for tag in ('small', 'large'):
        manifest = root / 'manifests/registry.ollama.ai/library/local' / tag
        manifest.parent.mkdir(parents=True, exist_ok=True)
        manifest.write_text(json.dumps({'layers': [layer], 'context': tag}))
    first = plan.weight_identity('local:small', root)
    second = plan.weight_identity('local:large', root)
    assert first['manifest_sha256'] != second['manifest_sha256']
    assert first['weight_set_sha256'] == second['weight_set_sha256']
    (root / 'blobs/sha256-abcd').unlink()
    with pytest.raises(ValueError, match='missing'):
        plan.weight_identity('local:small', root)


@pytest.mark.parametrize('remote', [False, True])
def test_metadata_requires_three_local_distinct_weight_sets(monkeypatch, remote):
    def read(path, data=None):
        if path == '/api/tags':
            return {'models': [{'name': model, 'digest': model} for model in plan.MODELS]}, 'catalog'
        value = {'capabilities': ['tools'], 'model_info': {'general.architecture': 'synthetic', 'synthetic.context_length': 16384}}
        if remote:
            value['remote_model'] = 'not-local'
        return value, 'show'
    monkeypatch.setattr(plan, 'read_json', read)
    monkeypatch.setattr(plan, 'weight_identity', lambda *_: {'weight_set_sha256': 'same-weights'})
    with pytest.raises(ValueError, match='local tool capability' if remote else 'distinct weight sets'):
        plan.model_metadata()


def test_read_only_prepare_declares_private_cases_and_no_inference(tmp_path, monkeypatch):
    monkeypatch.setattr(plan, 'source_identity', lambda: {'commit': 'frozen'})
    monkeypatch.setattr(plan, 'local_daemon', lambda: {'upstream': plan.UPSTREAM})
    monkeypatch.setattr(plan, 'model_metadata', lambda: [{'model': model, 'capabilities': {'context_window': 65536}} for model in plan.MODELS])
    output = tmp_path / 'declared'
    declared = plan.prepare(output, 'python@sha256:' + 'a' * 64, 'unix:///tmp/docker.sock')
    assert declared['status'] == 'declared_not_started'
    assert declared['attempt_limit'] == 1 and declared['private_cases_sha256'] == plan.sha(plan.CASES)
    assert declared['budgets'] == {'max_output_tokens': 4096, 'run_seconds': 100}
    assert list(output.iterdir()) == [output / 'plan.json']
    with pytest.raises(FileExistsError):
        plan.prepare(output, 'python@sha256:' + 'a' * 64, 'unix:///tmp/docker.sock')


def test_prepare_rejects_below_native_context_floor_before_creating_output(tmp_path, monkeypatch):
    monkeypatch.setattr(plan, 'source_identity', lambda: {'commit': 'frozen'})
    monkeypatch.setattr(plan, 'local_daemon', lambda: {'upstream': plan.UPSTREAM})
    monkeypatch.setattr(plan, 'model_metadata', lambda: [{'capabilities': {'context_window': 16384}}])
    with pytest.raises(ValueError, match='minimum context'):
        plan.prepare(tmp_path / 'rejected', 'python@sha256:' + 'a' * 64, 'unix:///tmp/docker.sock')
    assert not (tmp_path / 'rejected').exists()
