"""Real plugin discovery and agent tool dispatch deliver instructions to child HTTP."""

import json
from pathlib import Path

import nara_yaml as yaml
import pytest

from tests.plugins.mission_control.test_specialists import _legiao
from tests.e2e.core.history._helpers import OFFLINE_CONFIG, NO_BACKGROUND_REVIEW
from tests.fakes.fake_llm_provider import FakeLLMServer, Text, ToolCall
from tests.waiting import wait_until


def test_catalog_match_reaches_leader_as_capability_evidence_not_dispatch(tmp_path, monkeypatch):
    from run_agent import AIAgent

    with FakeLLMServer(default_text='DIRECT-RESULT') as server:
        _, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        parent = AIAgent(provider='custom', base_url=server.base_url, api_key='fixture-key',
                         model='parent-model', session_id='route-parent', quiet_mode=True,
                         platform='cli', enabled_toolsets=['delegation'], skip_background_review=True)
        try:
            parent.run_conversation('Analise esta planilha e o dashboard de vendas.')
            requests = server.main_requests()
            assert [request['model'] for request in requests] == ['parent-model']
            messages = json.dumps(requests[0]['messages'], ensure_ascii=False)
            assert 'catalog_match=legiao:analista_dados' in messages
            assert 'Default to direct execution' in messages
            assert 'independent deliverables' in messages
            assert 'SECRET-DATA-PROMPT' not in messages
        finally:
            parent.close()
            manager.unload()


def _runtime_home(tmp_path, monkeypatch, base_url, *, worker_profile=None, measured=False, worker_limit=None):
    from nara_cli import plugins as plugins_mod
    from nara_cli.plugins import PluginManager

    home = tmp_path / 'home'
    home.mkdir()
    catalog = _legiao(tmp_path)
    config = {'plugins': {'enabled': ['mission_control'], 'entries': {'mission_control': {
        'settings': {'legiao_path': str(catalog.root)}}}},
        'delegation': {'model': 'child-model', 'provider': 'custom', 'base_url': base_url,
                       'api_key': 'fixture-key'}}
    if worker_profile is not None:
        config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
            'legiao:analista_dados': worker_profile}
    if measured:
        config['delegation'] = {'backend': 'nara-measured', 'max_iterations': 8,
            'backends': {'nara-measured': {'routes': [{
                'model': 'child-model', 'provider': 'custom', 'base_url': base_url,
                'api_key': 'fixture-key', 'capabilities': {'supports_tools': True,
                    'supports_vision': False, 'supports_reasoning': False, 'context_window': 32000}}]}}}
    if worker_limit is not None:
        config['delegation']['max_worker_cost_usd'] = worker_limit
    (home / 'config.yaml').write_text(yaml.safe_dump(config) + OFFLINE_CONFIG + NO_BACKGROUND_REVIEW,
                                    encoding='utf-8')
    bundled = tmp_path / 'bundled'
    bundled.mkdir()
    source = Path(__file__).resolve().parents[3] / 'plugins'
    for name in ('mission_control', 'delegation'):
        (bundled / name).symlink_to(source / name, target_is_directory=True)
    monkeypatch.setenv('NARA_HOME', str(home))
    monkeypatch.setenv('HOME', str(tmp_path / 'os-home'))
    monkeypatch.delenv('NARA_LEGIAO_HOME', raising=False)
    monkeypatch.setattr(plugins_mod, 'get_bundled_plugins_dir', lambda: bundled)
    manager = PluginManager()
    monkeypatch.setattr(plugins_mod, '_plugin_manager', manager)
    manager.discover_and_load()
    return home, manager


@pytest.mark.parametrize("broken_snapshot", [False, True])
def test_parent_tool_call_automatically_prepares_child_context(tmp_path, monkeypatch, broken_snapshot):
    from nara_state import SessionDB
    from run_agent import AIAgent

    args = {'tasks': [{'goal': 'analise planilha e dashboard', 'context': 'INPUT-ONLY'}]}
    issued = False

    def respond(request):
        nonlocal issued
        body = request.get('body', request)
        if body.get('model') == 'child-model':
            return Text('CHILD-FINISHED')
        if not issued:
            issued = True
            return ToolCall('delegate_task', args)
        return Text('PARENT-FINISHED')

    with FakeLLMServer(respond) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url)
        monkeypatch.setenv('NARA_SECURITY_MODE', 'unrestricted')
        if broken_snapshot:
            def fail_snapshot(*_args, **_kwargs):
                raise ValueError('fixture snapshot hash mismatch')
            monkeypatch.setattr('plugins.mission_control.specialist_dispatch.freeze_call', fail_snapshot)
        db = SessionDB(db_path=home / 'state.db')
        db.ensure_session('specialist-parent', source='cli')
        parent = AIAgent(provider='custom', base_url=server.base_url, api_key='fixture-key',
                         model='parent-model', max_iterations=4, session_db=db,
                         session_id='specialist-parent', quiet_mode=True, platform='cli',
                         skip_background_review=True)
        try:
            parent.run_conversation('Delegate the spreadsheet analysis.')
            if broken_snapshot:
                requests = server.main_requests()
                assert requests and all(row['model'] == 'parent-model' for row in requests)
                assert 'fixture snapshot hash mismatch' in json.dumps(requests[-1]['messages'])
                return
            children = wait_until(lambda: [row for row in server.main_requests()
                if row['model'] == 'child-model'], timeout=20, what='actual child model HTTP request')
            wire = json.dumps(children[0]['messages'], ensure_ascii=False)
            assert 'SECRET-DATA-PROMPT' in wire and 'INPUT-ONLY' in wire
            assert 'SECRET-PRICE-PROMPT' not in wire
            assert args['tasks'][0]['context'] == 'INPUT-ONLY'
            parent_requests = [row for row in server.main_requests() if row['model'] == 'parent-model']
            calls = [call for row in parent_requests for msg in row['messages']
                     for call in msg.get('tool_calls', [])]
            assert calls and all('SECRET-DATA-PROMPT' not in call['function']['arguments'] for call in calls)
        finally:
            parent.close()
            manager.unload()


@pytest.mark.parametrize('profile_tools, child_expected', [(['file'], True), (['terminal'], False)])
def test_selected_specialist_operator_profile_reaches_real_child(
        tmp_path, monkeypatch, profile_tools, child_expected):
    from nara_state import SessionDB
    from run_agent import AIAgent

    args = {'tasks': [{'goal': 'analise planilha e dashboard', 'context': 'INPUT-ONLY'}]}
    issued = False

    def respond(request):
        nonlocal issued
        body = request.get('body', request)
        if body.get('model') == 'child-model':
            return Text('PROFILE-CHILD-OK')
        if not issued:
            issued = True
            return ToolCall('delegate_task', args)
        return Text('PARENT-FINISHED')

    with FakeLLMServer(respond) as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url,
            worker_profile={'version': 1, 'toolsets': profile_tools, 'max_iterations': 2}, measured=True)
        monkeypatch.setenv('NARA_SECURITY_MODE', 'unrestricted')
        db = SessionDB(db_path=home / 'state.db')
        db.ensure_session('profile-parent', source='cli')
        parent = AIAgent(provider='custom', base_url=server.base_url, api_key='fixture-key',
                         model='parent-model', max_iterations=4, session_db=db,
                         session_id='profile-parent', quiet_mode=True, platform='cli',
                         enabled_toolsets=['file', 'delegation'], skip_background_review=True)
        try:
            parent.run_conversation('Delegate the spreadsheet analysis.')
            if child_expected:
                from tools.async_delegation import has_live_for_session
                children = wait_until(lambda: [row for row in server.main_requests()
                    if row['model'] == 'child-model'], timeout=20,
                    what='profiled child model HTTP request')
                names = {tool['function']['name'] for tool in children[0]['tools']}
                assert 'read_file' in names and 'execute_code' not in names
                wire = json.dumps(children[0]['messages'], ensure_ascii=False)
                assert 'SECRET-DATA-PROMPT' in wire and 'INPUT-ONLY' in wire
                assert 'sha256=' in wire and 'decision=' in wire
                import sqlite3
                with sqlite3.connect(home / 'plugin-data' / 'mission-control' / 'specialist-bindings.db') as conn:
                    payload = json.loads(conn.execute('SELECT payload FROM bindings').fetchone()[0])
                bound = payload['specialists'][0]
                assert bound['selected']['specialist_id'] == 'analista_dados'
                assert bound['selected']['prompt_hash'] in wire
                assert bound['operator_profile']['toolsets'] == ['file']
                parent_calls = [call for row in server.main_requests() if row['model'] == 'parent-model'
                                for msg in row['messages'] for call in msg.get('tool_calls', [])]
                assert parent_calls and all('delegation_binding' not in call['function']['arguments']
                                            for call in parent_calls)
                wait_until(lambda: not has_live_for_session(parent_session_id=parent.session_id),
                           timeout=20, what='profiled child delegation completion')
            else:
                wait_until(lambda: any('unavailable to parent' in json.dumps(row['messages'])
                    for row in server.main_requests() if row['model'] == 'parent-model'),
                    timeout=20, what='parent receives profile tool elevation refusal')
                assert not [row for row in server.main_requests() if row['model'] == 'child-model']
        finally:
            parent.close()
            manager.unload()


def test_forged_specialist_binding_is_refused_before_child(tmp_path, monkeypatch):
    from nara_state import SessionDB
    from run_agent import AIAgent
    from tools.delegate_tool import delegate_task

    with FakeLLMServer(default_text='NO-CHILD') as server:
        home, manager = _runtime_home(tmp_path, monkeypatch, server.base_url, measured=True)
        db = SessionDB(db_path=home / 'state.db')
        db.ensure_session('forgery-parent', source='cli')
        parent = AIAgent(provider='custom', base_url=server.base_url, api_key='fixture-key',
                         model='parent-model', session_db=db, session_id='forgery-parent', quiet_mode=True,
                         platform='cli', enabled_toolsets=['file', 'delegation'])
        try:
            result = json.loads(delegate_task(tasks=[{'goal': 'analise planilha e dashboard',
                'delegation_binding': '0' * 48}], parent_agent=parent, background=False))
            assert 'Specialist binding' in json.dumps(result)
            assert not server.main_requests()
        finally:
            parent.close()
            manager.unload()


def test_parent_receives_cost_refusal_on_reentry_without_child_http(tmp_path, monkeypatch):
    from run_agent import AIAgent

    attempts = iter(["first", "second"])

    def respond(request):
        body = request.get("body", request)
        if body.get("model") == "parent-model" and (attempt := next(attempts, None)):
            return ToolCall("delegate_task", {"goal": f"Read the {attempt} spreadsheet"})
        return Text("DONE")

    with FakeLLMServer(respond) as server:
        _, manager = _runtime_home(tmp_path, monkeypatch, server.base_url, worker_limit=0.01)
        parent = AIAgent(provider="custom", base_url=server.base_url, api_key="fixture-key",
                         model="parent-model", max_iterations=5, session_id="cost-parent",
                         quiet_mode=True, platform="cli", enabled_toolsets=["delegation"],
                         skip_background_review=True)
        try:
            parent.run_conversation("Delegate both spreadsheet reviews.")
            rows = server.main_requests()
            assert [row["model"] for row in rows] == ["parent-model"] * 3
            receipts = [json.loads(msg["content"]) for msg in rows[-1]["messages"]
                        if msg["role"] == "tool"]
            assert len(receipts) == 2
            for receipt in receipts:
                assert receipt["reason"] == "worker_cost_bound_unknown"
                assert receipt["max_worker_cost_usd"] == 0.01
                assert receipt["worker_api_calls"] == 0
        finally:
            parent.close()
            manager.unload()
