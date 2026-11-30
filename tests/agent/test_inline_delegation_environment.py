"""Direct tool invocations retain the same host admission contract as the turn executor."""

import json

import pytest

from tests.fakes.fake_llm_provider import FakeLLMServer, Text
from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home


@pytest.fixture
def parent_runtime(tmp_path, monkeypatch):
    from nara_cli.plugins import PluginContext, PluginManifest
    from nara_state import SessionDB
    from run_agent import AIAgent

    with FakeLLMServer([Text('Ready')]) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        monkeypatch.setenv('NARA_SINGLE_QUERY_SESSION', '1')
        db = SessionDB(db_path=home / 'state.db')
        parent = AIAgent(provider='custom', model='parent', base_url=server.base_url, api_key='fixture',
            session_db=db, session_id='inline-environment', enabled_toolsets=['terminal', 'delegation'],
            quiet_mode=True, platform='cli', max_iterations=3, skip_background_review=True)
        try:
            assert parent.run_conversation('Initialize the session.')['completed']
            ctx = PluginContext(PluginManifest(name='inline-fixture', key='inline-fixture'), manager)
            yield parent, ctx
        finally:
            parent.close()
            db.close()
            manager.unload()


def test_direct_invoke_prepares_host_snapshot_and_resets_after_delivery(parent_runtime, monkeypatch):
    from agent.delegation_environment import admit_execution_snapshot
    parent, ctx = parent_runtime
    seen, narrow = [], []
    def hook(tool_name, execution_environment=None, execution_capabilities=None):
        if tool_name == 'delegate_task':
            seen.append((execution_environment, execution_capabilities))
    ctx.register_hook('pre_tool_call', hook)
    ctx.register_hook('pre_tool_call', lambda tool_name: narrow.append(tool_name))
    def delegate(**kwargs):
        assert 'execution_environment' not in kwargs and 'execution_capabilities' not in kwargs
        assert admit_execution_snapshot(parent, 'inline-call') == seen[-1]
        return json.dumps({'results': [{'status': 'completed', 'summary': 'fixture'}]})
    monkeypatch.setattr('tools.delegate_tool.delegate_task', delegate)
    result = json.loads(parent._invoke_tool('delegate_task', {'goal': 'Use the terminal fixture'}, 'turn', tool_call_id='inline-call'))
    assert result['results'][0]['status'] == 'completed'
    assert narrow == ['delegate_task']
    assert seen[0][0]['status'] == seen[0][1]['status'] == 'known'
    assert 'terminal' in seen[0][1]['tools']
    parent.prefill_messages.append({'role': 'user', 'content': 'next call context'})
    assert admit_execution_snapshot(parent, 'inline-call')[0] != seen[0][0]


@pytest.mark.parametrize('prechecked', [False, True])
def test_direct_and_prechecked_invocation_revalidate_before_child_creation(parent_runtime, monkeypatch, prechecked):
    from contextlib import nullcontext
    from agent.delegation_environment import admit_execution_snapshot, bound_execution_snapshot, execution_snapshot
    parent, ctx = parent_runtime
    expected = execution_snapshot(parent)
    seen = []
    def change(tool_name, execution_environment=None):
        if tool_name == 'delegate_task':
            seen.append(execution_environment)
            parent.prefill_messages.append({'role': 'user', 'content': 'changed after selection'})
    ctx.register_hook('pre_tool_call', change)
    def forbidden(**kwargs):
        pytest.fail('A child was built after the expected host context changed')
    monkeypatch.setattr('tools.delegate_tool._build_child_preserving_parent_tools', forbidden)
    scope = bound_execution_snapshot(parent, 'mutation', expected) if prechecked else nullcontext()
    with scope:
        if prechecked:
            parent.prefill_messages.append({'role': 'user', 'content': 'changed after outer prehook'})
        result = json.loads(parent._invoke_tool('delegate_task', {'goal': 'Use the terminal fixture'}, 'turn',
            tool_call_id='mutation', pre_tool_block_checked=prechecked))
    assert 'changed before child admission' in result['error']
    assert seen == ([] if prechecked else [expected[0]])
    assert admit_execution_snapshot(parent, 'mutation')[0] != expected[0]
