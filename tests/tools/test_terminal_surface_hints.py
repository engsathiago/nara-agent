"""Tool guidance follows each rendered surface without mutating cached schemas."""

import copy
import json
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize('reverse', [False, True])
def test_dynamic_terminal_guidance_is_scoped_and_shared_definitions_stay_pristine(reverse):
    from model_tools import _apply_dynamic_schemas
    from tools.terminal_tool import TERMINAL_SCHEMA
    from toolsets import agent_tool_surface

    shared = {'type': 'function', 'function': copy.deepcopy(TERMINAL_SCHEMA)}
    original = copy.deepcopy(shared)
    names = ['read_file', 'search_files', 'patch', 'write_file', 'process_manage']
    full = [shared, *[{'type': 'function', 'function': {'name': name, 'description': name,
                      'parameters': {'type': 'object', 'properties': {}}}} for name in names]]
    parent = SimpleNamespace(platform='subagent', side_agent=True, _delegate_depth=1)
    results = []
    selections = [full, [shared], full] if reverse else [[shared], full, [shared]]
    for definitions in selections:
        rendered = agent_tool_surface(parent, _apply_dynamic_schemas(definitions))
        terminal = next(tool['function'] for tool in rendered if tool['function']['name'] == 'terminal')
        if len(definitions) == 1:
            assert not any(name in json.dumps(terminal) for name in names)
            assert 'shell' in terminal['description']
        else:
            assert all(name in terminal['description'] for name in names)
            assert 'process_manage' in terminal['parameters']['properties']['pty']['description']
        results.append(rendered)
    assert results[0] == results[2]
    assert shared == original


def test_final_surface_keeps_tool_search_bridge_without_direct_unavailable_references():
    from model_tools import _apply_dynamic_schemas
    from tools.terminal_tool import TERMINAL_SCHEMA
    from toolsets import agent_tool_surface

    full = [{'type': 'function', 'function': copy.deepcopy(TERMINAL_SCHEMA)},
            {'type': 'function', 'function': {'name': 'process_manage', 'parameters': {}}}]
    from tools.terminal_tool_description import render_terminal_surface
    before_deferral = _apply_dynamic_schemas(full)
    confined = render_terminal_surface([before_deferral[0]])
    assert 'process_manage' not in json.dumps(confined[0])
    bridge = {'type': 'function', 'function': {'name': 'tool_call', 'description': 'Call a deferred tool', 'parameters': {}}}
    final = agent_tool_surface(SimpleNamespace(platform='subagent', side_agent=True, _delegate_depth=1),
                               [before_deferral[0], bridge])
    assert final[1] == bridge
    assert 'process_manage' not in json.dumps(final[0])
    assert 'process_manage' in json.dumps(before_deferral[0])
