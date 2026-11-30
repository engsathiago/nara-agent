"""Final terminal-only wire schemas and backend hints agree and stay cached."""

import json

from tests.fakes.fake_llm_provider import FakeLLMServer, Text
from tests.plugins.mission_control.test_specialist_dispatch_runtime import _runtime_home


def test_narrowed_agent_wire_hints_match_exposed_tools_across_turns(tmp_path, monkeypatch):
    from model_tools import _apply_dynamic_schemas
    from nara_state import SessionDB
    from run_agent import AIAgent

    with FakeLLMServer([Text('Ready'), Text('Still ready')]) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        monkeypatch.setenv('TERMINAL_ENV', 'local')
        monkeypatch.setattr('agent.prompt_builder._probe_remote_backend', lambda _: '  OS: Linux fixture')
        db = SessionDB(db_path=home / 'state.db')
        agent = AIAgent(model='parent', provider='custom', base_url=server.base_url, api_key='fixture',
                       session_db=db, session_id='surface-hints', enabled_toolsets=['terminal'], side_agent=True,
                       quiet_mode=True, platform='subagent', skip_context_files=True, skip_background_review=True)
        try:
            monkeypatch.setenv('TERMINAL_ENV', 'docker')
            agent.tools = _apply_dynamic_schemas([tool for tool in agent.tools if tool['function']['name'] == 'terminal'])
            assert agent.tools and agent.tools[0]['function']['name'] == 'terminal'
            agent.valid_tool_names = {'terminal'}
            assert agent.run_conversation('Say ready.')['completed']
            assert agent.run_conversation('Say still ready.')['completed']
            requests = server.main_requests()
            first, second = requests[0], requests[1]
            assert first['tools'] == second['tools']
            assert not any(name in json.dumps(first['tools']) for name in ('read_file', 'search_files', 'patch', 'write_file', 'process_manage'))
            system = next(row['content'] for row in first['messages'] if row['role'] == 'system')
            later = next(row['content'] for row in second['messages'] if row['role'] == 'system')
            assert system == later
            environment = system.split('# Nara runtime environment', 1)[1].split('<!-- End Nara runtime environment -->', 1)[0]
            assert '`terminal`' in environment
            assert not any(name in environment for name in ('read_file', 'search_files', 'patch', 'write_file'))
        finally:
            agent.close()
            db.close()
            manager.unload()


def test_backend_hint_does_not_recommend_missing_terminal(monkeypatch):
    from agent.prompt_builder import _remote_backend_hint
    monkeypatch.setattr('agent.prompt_builder._probe_remote_backend', lambda _: None)
    for available in (set(), {'read_file'}, None):
        hint = _remote_backend_hint('docker', available_tools=available)
        assert 'terminal call' not in hint and '`terminal`' not in hint
        assert 'Your available shell and file tools' not in hint
