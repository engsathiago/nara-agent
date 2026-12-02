"""Freeze a local scoped execution choice in the existing delegation binding."""

import copy
import re

from agent.delegation_provider import DelegationRouteError
from nara_cli.config import load_config_readonly
from plugins.mission_control.specialist_bindings import canonical, digest


def scoped_parameters(settings):
    if settings.get('scoped_terminal') is None and settings.get('scoped_workspace') is None:
        return {}
    from plugins.mission_control.workspace_routing import workspace_parameters
    return {
        'execution': {'type': 'string', 'enum': ['default'] + (['scoped_terminal'] if settings.get('scoped_terminal') else []) + (['scoped_workspace'] if settings.get('scoped_workspace') else []),
                      'description': 'Use scoped_terminal for assigned memory records, or scoped_workspace for isolated file handoff. Workspace inputs are in /opt/nara-worker/inbox; write required output files in /opt/nara-worker/outbox. Requires joined/inline execution.'},
        'memory_ids': {'type': 'array', 'items': {'type': 'string', 'minLength': 1, 'maxLength': 128}, 'minItems': 0, 'maxItems': 32,
                       'uniqueItems': True, 'description': 'Exact existing memory record IDs granted to this scoped task.'},
        **workspace_parameters(settings),
    }


def scoped_request(task):
    mode = task.get('execution', 'default')
    if mode == 'scoped_workspace':
        from plugins.mission_control.workspace_routing import workspace_request
        return workspace_request(task)
    if task.get('input_artifacts') is not None:
        raise DelegationRouteError('input_artifacts requires execution scoped_workspace')
    if mode not in ('default', 'scoped_terminal'):
        raise DelegationRouteError('execution must be default or scoped_terminal')
    if mode == 'default':
        if task.get('memory_ids') is not None:
            raise DelegationRouteError('memory_ids requires execution: scoped_terminal')
        return False
    if task.get('requires_vision') is True:
        raise DelegationRouteError('Scoped terminal does not support image input or requires_vision')
    ids = task.get('memory_ids')
    if (not isinstance(ids, list) or not 1 <= len(ids) <= 32
            or any(not isinstance(item, str) or not item.strip() or len(item) > 128 for item in ids)
            or len(set(ids)) != len(ids)):
        raise DelegationRouteError('scoped_terminal requires 1-32 distinct nonempty memory_ids')
    return True


def _config_hash(config):
    current = load_config_readonly() or {}
    active = current.get('delegation') or {}
    if any(canonical(active.get(key)) != canonical(value) for key, value in config.items()):
        raise DelegationRouteError('Scoped delegation configuration changed before dispatch')
    # Only the hash is stored. In particular, other configured routes may contain credentials.
    return digest(canonical(current))


def _terminal(config):
    settings = ((config.get('backends') or {}).get('nara-measured') or {}).get('scoped_terminal')
    if (not isinstance(settings, dict) or set(settings) != {'image', 'docker_host'}
            or any(not isinstance(value, str) or not value for value in settings.values())):
        raise DelegationRouteError('Configure scoped_terminal with image and docker_host before scoped delegation')
    if config.get('fallback_providers') or config.get('request_overrides'):
        raise DelegationRouteError('Scoped delegation does not accept fallback providers or request overrides')
    return copy.deepcopy(settings)


def _local_route(route):
    allowed = {'provider', 'model', 'base_url', 'api_key', 'api_mode', 'worker_profile',
               'fallback_providers', 'request_overrides'}
    endpoint = re.fullmatch(r'http://127\.0\.0\.1:([1-9][0-9]{0,4})/v1', str(route.get('base_url', '')))
    return (not set(route) - allowed and route.get('provider') == 'custom'
            and endpoint is not None and int(endpoint[1]) <= 65535
            and route.get('api_key') in (None, 'no-key-required')
            and route.get('api_mode') in (None, 'chat_completions')
            and not route.get('fallback_providers') and not route.get('request_overrides'))


def prepare_scoped_route(task, config, bound):
    """Select once before dispatch; later statistics cannot silently reroute a replay."""
    from plugins.mission_control.measured_delegation import _pool, scoped_context_failure, scoped_worker_profile

    if task.get('execution') == 'scoped_workspace':
        from plugins.mission_control.workspace_routing import prepare_workspace_route
        return prepare_workspace_route(task, config, bound)

    scoped_request(task)
    terminal = _terminal(config)
    candidates, routes = _pool((config.get('backends') or {}).get('nara-measured') or {})
    from plugins.mission_control.model_inventory import inventory_pool
    candidates, routes = inventory_pool(candidates, routes, bound.get('model_inventory'), local_only=True)
    profiles = {}
    for candidate in candidates:
        key = (candidate.provider, candidate.model)
        if _local_route(routes[key]):
            profile = scoped_worker_profile(routes[key], bound, config)
            if profile is not None:
                profiles[key] = profile
    candidates = [candidate for candidate in candidates if (candidate.provider, candidate.model) in profiles]
    from plugins.mission_control.worker_routing import select_worker
    effective = {}
    for key, profile in profiles.items():
        effective[key] = {name: value for name, value in routes[key].items()
                          if name in {'provider', 'model', 'base_url', 'api_mode'}}
        effective[key].update(worker_profile=profile, scoped_execution={
            'version': 1, 'backend': 'ollama-local-terminal',
            'memory_ids': copy.deepcopy(task['memory_ids']), 'terminal': terminal})
    selected = select_worker(candidates, effective, task, bound)
    if selected is None:
        raise DelegationRouteError(scoped_context_failure(candidates, task)
                                   or 'No configured local scoped route satisfies this task')
    key = (selected.provider, selected.model)
    route = {name: value for name, value in routes[key].items()
             if name in {'provider', 'model', 'base_url', 'api_mode'}}
    route.update(worker_profile=profiles[key], scoped_execution={
        'version': 1, 'backend': 'ollama-local-terminal',
        'memory_ids': copy.deepcopy(task['memory_ids']), 'terminal': terminal,
    })
    specialist = bound.get('selected')
    route['label'] = (f"{specialist['source']}:{specialist['specialist_id']} sha256={specialist['prompt_hash']}"
                      if specialist else 'Scoped task without a matching specialist')
    result = {'scoped_route': route, 'routing_config_hash': _config_hash(config),
              'model_recommendation': selected.to_dict()}
    if bound.get('evaluation'):
        from plugins.mission_control.outcome_contracts import configuration_key
        result['configuration_key'] = configuration_key(bound, route)
    return result


def frozen_scoped_route(bound, config):
    if bound.get('scoped_route', {}).get('scoped_execution', {}).get('version') != 2:
        _terminal(config)
    if bound.get('routing_config_hash') != _config_hash(config):
        raise DelegationRouteError('Scoped delegation configuration changed; prepare a new tool call')
    route = bound.get('scoped_route')
    if not isinstance(route, dict) or not isinstance(route.get('scoped_execution'), dict):
        raise DelegationRouteError('Scoped delegation has no frozen execution route')
    result = copy.deepcopy(route)
    if bound.get('evaluation'):
        from plugins.mission_control.worker_routing import validate_evaluation_config, _label
        validate_evaluation_config(bound)
        result['observation_context'] = {'version': 1, 'binding_token': bound['binding_token']}
        result['label'] = _label(bound)
    if result['scoped_execution'].get('version') == 2:
        result['observation_context'] = {'version': 1, 'binding_token': bound['binding_token']}
    return result
