"""Local benchmark settings must reach the actual serialized model request."""

import pytest

from evals.model_comparison.run_local import write_profile
from tests.fakes.fake_llm_provider import FakeLLMServer, Text


def test_local_benchmark_cap_reaches_provider_http(tmp_path, monkeypatch):
    from agent.plugin_llm import PluginLlm
    from nara_cli.plugins import discover_plugins, get_plugin_manager

    monkeypatch.setenv('NARA_HOME', str(tmp_path))
    with FakeLLMServer(default_text='{"ok":true}', aux=lambda _: Text('{"ok":true}')) as server:
        write_profile(tmp_path, ['local-fixture'], [], 1536, base_url=server.base_url)
        discover_plugins(force=True)
        try:
            result = PluginLlm(plugin_id='mission_control').complete_structured(
                instructions='Return JSON.', input=[{'type':'text', 'text':'bounded probe'}],
                json_schema={'type':'object', 'properties':{'ok':{'type':'boolean'}},
                             'required':['ok'], 'additionalProperties':False},
                provider='custom', model='local-fixture', task='nara_model_benchmark',
                max_tokens=1536, timeout=10)
            assert result.parsed == {'ok': True}
            body = server.requests[-1]['body']
            assert body.get('max_tokens') == 1536, body
            assert body['reasoning_effort'] == 'none'
        finally:
            get_plugin_manager().unload()


@pytest.mark.parametrize('cap', [True, 0, 15, 8193, '1024'])
def test_invalid_output_caps_do_not_write_profiles(tmp_path, cap):
    with pytest.raises(ValueError, match='output cap'):
        write_profile(tmp_path, ['local-fixture'], [], cap)
    assert not (tmp_path / 'config.yaml').exists()
