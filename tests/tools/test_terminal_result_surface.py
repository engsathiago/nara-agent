"""Terminal result guidance follows the dispatching session, never another session or model args."""

import json
from types import SimpleNamespace

import pytest


@pytest.fixture
def dispatch(monkeypatch, tmp_path):
    import model_tools
    import tools.terminal_tool as terminal
    import tools.terminal_tool_background as background

    spill = tmp_path / 'captured.log'
    spill.write_text('captured output')
    state = SimpleNamespace(backend='local', async_supported=True, child=False, spawned=[], calls=[],
                            result={'output': 'head ... tail', 'returncode': 0,
                                    'full_output_path': str(spill), 'output_total_chars': 1000})

    def execute(command, **kwargs):
        state.calls.append(command)
        return dict(state.result)

    def spawn(*args, **kwargs):
        state.spawned.append(kwargs)
        return SimpleNamespace(id='proc_fixture', pid=123, watcher_platform='', notify_on_complete=False)

    env = SimpleNamespace(execute=execute, cwd=str(tmp_path), host_cwd=None)
    monkeypatch.setattr(terminal, '_get_env_config', lambda: {
        'env_type': state.backend, 'timeout': 30, 'cwd': str(tmp_path), 'host_cwd': None,
        'docker_image': '', 'modal_image': '', 'daytona_image': ''})
    monkeypatch.setattr(terminal, '_acquire_env', lambda *a: env)
    monkeypatch.setattr(terminal, '_pre_exec_block', lambda *a, **kw: None)
    monkeypatch.setattr(terminal, '_run_approval_guards', lambda *a, **kw: SimpleNamespace(note=None, approved_run=False))
    monkeypatch.setattr(background, '_spawn', spawn)
    monkeypatch.setattr('gateway.session_context.async_delivery_supported', lambda: state.async_supported)
    monkeypatch.setattr('agent.delegation_context.is_delegated_child_context', lambda: state.child)
    # Deliberately conflicting process-global catalog must never supply terminal guidance.
    monkeypatch.setattr(model_tools, '_last_resolved_tool_names', ['terminal', 'process_manage', 'read_file', 'skill_view'])

    def call(args, names):
        return json.loads(model_tools.handle_function_call('terminal', args, task_id='surface-fixture', enabled_tools=names))

    state.host_call = lambda: json.loads(terminal.terminal_tool(
        'echo fixture', _host_local=True, enabled_tools=['terminal', 'read_file', 'search_files']))
    return state, call


def test_spill_guidance_tracks_each_call_and_host_location(dispatch):
    state, call = dispatch
    for names in (['terminal'], ['terminal', 'read_file', 'search_files'], ['terminal'], None, [], ['tool_call']):
        result = call({'command': 'echo fixture', 'enabled_tools': ['read_file', 'search_files']}, names)
        assert result['error'] is None, result
        note = result['truncation_note']
        assert ('read_file' in note) == ('read_file' in (names or []))
        assert ('search_files' in note) == ('search_files' in (names or []))
        assert result['full_output_path'].endswith('captured.log')
    state.backend = 'docker'
    remote = call({'command': 'echo fixture'}, ['terminal', 'read_file', 'search_files'])
    assert remote['error'] is None, remote
    assert 'host' in remote['truncation_note']
    assert all(name not in remote['truncation_note'] for name in ('read_file', 'search_files', 'terminal('))
    assert len(state.calls) == 7
    forced = state.host_call()
    assert forced['error'] is None, forced
    assert 'host' in forced['truncation_note']
    assert all(name not in forced['truncation_note'] for name in ('read_file', 'search_files', 'terminal('))


@pytest.mark.parametrize('mode, args, field, async_supported, child', [
    ('background', {'command': 'echo fixture', 'background': True}, 'hint', True, False),
    ('auto', {'command': 'echo fixture &'}, 'auto_backgrounded', True, False),
    ('promoted', {'command': 'echo fixture', 'timeout': 9999}, 'promoted_from_foreground', False, False),
    ('finite', {'command': 'echo fixture', 'background': True, 'notify': True}, 'notify_unsupported', False, False),
    ('subagent', {'command': 'echo fixture', 'background': True, 'notify': True}, 'subagent_note', True, True),
    ('yield', {'command': 'echo fixture'}, 'note', True, False),
    ('ci', {'command': 'echo statusCheckRollup', 'background': True}, 'hint', True, False),
    ('pty', {'command': 'gh auth login --with-token', 'background': True, 'pty': True}, 'pty_note', True, False),
])
def test_process_guidance_tracks_each_call_without_changing_execution(dispatch, mode, args, field, async_supported, child):
    state, call = dispatch
    state.async_supported, state.child = async_supported, child
    if mode == 'yield':
        state.result = {'output': 'partial', 'yielded_session_id': 'proc_fixture', 'pid': 123}
    for names in (['terminal'], ['terminal', 'process_manage', 'skill_view'], ['terminal'], None, [], ['tool_call']):
        result = call({**args, 'enabled_tools': ['process_manage', 'skill_view']}, names)
        assert result['error'] is None, result
        note = result[field]
        assert ('process_manage' in note) == ('process_manage' in (names or [])), note
        assert 'process(action' not in json.dumps(result)
        assert ('skill_view' in note) == (mode == 'ci' and 'skill_view' in (names or []))
        assert result['session_id'] == 'proc_fixture'
        if mode in ('finite', 'promoted', 'subagent'):
            assert result['notify_on_complete'] is False
    assert len(state.calls if mode == 'yield' else state.spawned) == 6
    if mode == 'pty':
        assert all(not row['effective_pty'] for row in state.spawned)
    if mode != 'yield':
        assert all(row['command'] == args['command'].removesuffix(' &') for row in state.spawned)


@pytest.mark.parametrize('args, target', [({'code': 'print(1)'}, 'execute_code'),
                                         ({'command': 'echo fixture', 'pty': True}, 'process_manage')])
def test_invalid_call_guidance_does_not_offer_missing_tools(dispatch, args, target):
    state, call = dispatch
    for names in (['terminal'], ['terminal', target], ['terminal'], None, []):
        result = call({**args, 'enabled_tools': [target]}, names)
        assert result['error'], result
        assert (target in result['error']) == (target in (names or []))
        assert 'process(action' not in result['error']
        assert 'terminal(command=' in result['error']
        assert 'session_id above' not in result['error']
    assert not state.calls and not state.spawned
