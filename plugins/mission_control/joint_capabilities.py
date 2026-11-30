"""Validate host-owned tool availability before evaluating specialist/model combinations."""

import re

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.specialist_bindings import canonical, digest


def required_tools(task):
    value = task.get('required_tools', [])
    if (not isinstance(value, list) or len(value) > 64 or ('required_tools' in task and not value)
            or any(not isinstance(name, str) or not name or len(name) > 128 for name in value)
            or len(set(value)) != len(value)):
        raise DelegationRouteError('required_tools must contain 1-64 unique exact tool names')
    return set(value) | ({'terminal'} if task.get('execution') == 'scoped_terminal' else set())


def _names(value):
    return (isinstance(value, list) and len(value) <= 512
            and all(isinstance(name, str) and 0 < len(name) <= 128 for name in value)
            and len(set(value)) == len(value))


def validate_capabilities(value, environment):
    if value is None or (isinstance(value, dict) and value.get('status') == 'unknown'):
        return None
    fields = {'version', 'status', 'environment_sha256', 'sha256', 'role', 'tools', 'toolsets', 'default_tools'}
    if (not isinstance(value, dict) or set(value) != fields or type(value['version']) is not int
            or value['version'] != 1 or value['status'] != 'known'
            or value['role'] not in ('leaf', 'orchestrator')
            or len(canonical(value).encode()) > 65536):
        raise DelegationRouteError('Invalid host execution capabilities')
    groups = value['toolsets']
    if (not _names(value['tools']) or not _names(value['default_tools']) or not isinstance(groups, dict)
            or len(groups) > 128 or any(not isinstance(name, str) or not name or len(name) > 128
                                       or not _names(tools) for name, tools in groups.items())):
        raise DelegationRouteError('Invalid host tool capability inventory')
    if not set(value['default_tools']) <= set(value['tools']) or any(
            not set(tools) <= set(value['tools']) for tools in groups.values()):
        raise DelegationRouteError('Host toolsets exceed the host tool inventory')
    payload = {key: item for key, item in value.items() if key not in {'sha256', 'environment_sha256'}}
    if (not isinstance(environment, dict) or environment.get('version') != 2
            or environment.get('status') != 'known' or value['environment_sha256'] != environment.get('sha256')
            or not re.fullmatch(r'[0-9a-f]{64}', str(value['sha256'])) or digest(canonical(payload)) != value['sha256']
            or environment['components'].get('capabilities_sha256') != value['sha256']):
        raise DelegationRouteError('Host capabilities do not match the frozen execution environment')
    return value


def effective_tools(route, capabilities):
    profile = route.get('worker_profile')
    if profile is None:
        return set(capabilities['default_tools'])
    result = set()
    for name in profile['toolsets']:
        if name not in capabilities['toolsets']:
            return set()
        result.update(capabilities['toolsets'][name])
    if route.get('scoped_execution', {}).get('backend') == 'ollama-local-terminal':
        result.intersection_update({'terminal'})
    if route.get('scoped_execution', {}).get('backend') == 'ollama-local-workspace':
        from plugins.mission_control.workspace_routing import WORKSPACE_TOOLS
        result.intersection_update(set().union(*WORKSPACE_TOOLS.values()))
    return result
