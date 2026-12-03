"""Operator-configured workspace contracts select the existing scoped execution adapter."""

import copy
import re

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.delivery_contracts import selectors


WORKSPACE_TOOLS = {'file': {'read_file', 'search_files', 'write_file', 'patch'}, 'terminal': {'terminal'}}


def workspace_parameters(settings):
    if settings.get('scoped_workspace') is None:
        return {}
    return {'input_artifacts': {'type': 'array', 'maxItems': 20, 'items': {'type': 'object',
        'properties': {key: {'type': 'string'} for key in ('delivery_id', 'source_path', 'path')},
        'required': ['delivery_id', 'source_path', 'path'], 'additionalProperties': False},
        'description': 'Files from completed deliveries in this mission, copied to /opt/nara-worker/inbox/path in a new private workspace. Requires execution scoped_workspace.'}}


def workspace_request(task):
    if task.get('requires_vision') is True:
        raise DelegationRouteError('Scoped workspace does not support image input')
    selectors(task.get('input_artifacts', []))
    ids = task.get('memory_ids', [])
    if (not isinstance(ids, list) or len(ids) > 32 or any(not isinstance(item, str) or not 0 < len(item) <= 128 for item in ids)
            or len(set(ids)) != len(ids)):
        raise DelegationRouteError('Scoped workspace memory_ids must contain at most 32 distinct IDs')
    return True


def _settings(config):
    settings = ((config.get('backends') or {}).get('nara-measured') or {}).get('scoped_workspace')
    if not isinstance(settings, dict) or set(settings) != {'terminal', 'budgets', 'output_contracts'}:
        raise DelegationRouteError('Configure scoped_workspace terminal, budgets and output_contracts by task category')
    if not isinstance(settings['output_contracts'], dict):
        raise DelegationRouteError('Workspace output_contracts must be a category mapping')
    budgets = settings['budgets']
    if not isinstance(budgets, dict) or set(budgets) != {'max_output_tokens', 'run_seconds'}:
        raise DelegationRouteError('Workspace budgets require max_output_tokens and run_seconds')
    for name, lower, upper in (('max_output_tokens', 128, 8192), ('run_seconds', 5, 100)):
        if type(budgets[name]) is not int or not lower <= budgets[name] <= upper:
            raise DelegationRouteError('Workspace budget is outside its supported bounds')
    terminal = settings['terminal']
    if not isinstance(terminal, dict) or set(terminal) != {'image', 'docker_host'}:
        raise DelegationRouteError('Workspace terminal requires image and docker_host')
    if config.get('fallback_providers') or config.get('request_overrides'):
        raise DelegationRouteError('Workspace cannot inherit fallback providers or request overrides')
    return settings


def freeze_workspace_spec(task, config, session_id):
    from plugins.mission_control.delegate_workers import _owner
    from plugins.mission_control.store import MissionStore
    from plugins.mission_control.worker_deliveries import freeze_workspace
    workspace_request(task)
    settings = _settings(config)
    contract = settings['output_contracts'].get(task.get('task_category'))
    if contract is None:
        raise DelegationRouteError('Workspace task requires an operator-configured category output contract')
    mission = _owner(MissionStore.open_default(), session_id, None)
    if mission is None:
        raise DelegationRouteError('Workspace task requires an active canonical mission')
    return {'version': 2, 'backend': 'ollama-local-workspace', 'memory_ids': copy.deepcopy(task.get('memory_ids', [])),
            'terminal': copy.deepcopy(settings['terminal']), 'budgets': copy.deepcopy(settings['budgets']),
            'workspace': freeze_workspace(mission.mission_id, task.get('input_artifacts', []), contract)}


def workspace_route(route, bound, task, config):
    from plugins.mission_control.specialist_scoped_routes import _local_route
    from plugins.mission_control.worker_routing import effective_profile
    cloud = _cloud_route(route)
    if not cloud and not _local_route(route):
        return None, 'workspace_backend_incompatible'
    left, right = bound.get('operator_profile'), route.get('worker_profile')
    if left and right and not set(left['toolsets']) & set(right['toolsets']):
        return None, 'specialist_route_profile_intersection_empty'
    result = effective_profile(route, bound)
    profile = result.get('worker_profile')
    if not profile or not profile['toolsets'] or not set(profile['toolsets']) <= WORKSPACE_TOOLS.keys():
        return None, 'workspace_requires_file_or_terminal_profile'
    tools = set().union(*(WORKSPACE_TOOLS[key] for key in profile['toolsets']))
    if not set(task.get('required_tools', [])) <= tools:
        return None, 'required_tools_unavailable'
    result = {key: value for key, value in result.items() if key in {'provider', 'model', 'base_url', 'api_mode'}}
    result['worker_profile'] = {**profile, 'toolsets': sorted(profile['toolsets']),
                                'max_iterations': min(profile['max_iterations'], config.get('max_iterations', 8), 8)}
    result['scoped_execution'] = copy.deepcopy(bound['workspace_spec'])
    if cloud:
        result['scoped_execution']['backend'] = 'ollama-cloud-workspace'
    return result, None


def _cloud_route(route):
    allowed = {'provider', 'model', 'base_url', 'api_mode', 'worker_profile'}
    return (not set(route) - allowed and route.get('provider') == 'ollama-cloud'
            and route.get('base_url') == 'https://ollama.com/v1'
            and route.get('api_mode') in (None, 'chat_completions')
            and isinstance(route.get('model'), str)
            and re.fullmatch(r'[A-Za-z0-9_.-]+:cloud', route['model']) is not None)


def prepare_workspace_route(task, config, bound):
    from plugins.mission_control.measured_delegation import _pool, scoped_context_failure
    from plugins.mission_control.model_inventory import inventory_pool
    from plugins.mission_control.outcome_contracts import configuration_key
    from plugins.mission_control.specialist_scoped_routes import _config_hash
    from plugins.mission_control.worker_routing import select_worker
    candidates, routes = _pool((config.get('backends') or {}).get('nara-measured') or {})
    candidates, routes = inventory_pool(candidates, routes, bound.get('model_inventory'))
    effective = {}
    for candidate in candidates:
        key = (candidate.provider, candidate.model)
        route, _ = workspace_route(routes[key], bound, task, config)
        if route:
            effective[key] = route
    candidates = [candidate for candidate in candidates if (candidate.provider, candidate.model) in effective]
    selected = select_worker(candidates, effective, task, bound)
    if selected is None:
        raise DelegationRouteError(scoped_context_failure(candidates, task)
                                   or 'No configured workspace route satisfies the task profile')
    route = effective[(selected.provider, selected.model)]
    bound['workspace_spec'] = copy.deepcopy(route['scoped_execution'])
    result = {'scoped_route': route, 'routing_config_hash': _config_hash(config), 'model_recommendation': selected.to_dict()}
    if bound.get('evaluation'):
        result['configuration_key'] = configuration_key(bound, route)
    return result


def workspace_configuration(spec):
    """Input identity varies between cases; tool/output/budget policy stays part of the cohort."""
    result = copy.deepcopy(spec)
    result.pop('memory_ids', None)
    result['workspace'] = {key: value for key, value in result['workspace'].items()
                           if key not in {'inputs', 'input_manifest_sha256'}}
    return result
