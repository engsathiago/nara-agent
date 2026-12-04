"""Frozen ordinary-task routing with separately verified observational outcomes."""

import copy
from dataclasses import replace

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.outcome_contracts import configuration_key, known_execution_environment, read_contract, runtime_fingerprint
from plugins.mission_control.model_benchmark_schema import execution_fingerprint
from plugins.mission_control.specialist_bindings import canonical, digest


class _DisjointWorkerProfiles(DelegationRouteError):
    pass


def effective_profile(route, bound):
    from tools.delegate_tool_routes import _worker_profile
    profile = _worker_profile(bound.get('operator_profile'))
    if profile is None:
        return copy.deepcopy(route)
    result = copy.deepcopy(route)
    existing = result.get('worker_profile')
    if existing is not None:
        current = _worker_profile(existing)
        profile = {'version': 1, 'toolsets': [name for name in profile['toolsets'] if name in current['toolsets']],
                   'max_iterations': min(profile['max_iterations'], current['max_iterations'])}
        if not profile['toolsets']:
            raise _DisjointWorkerProfiles('Specialist and model worker profiles have no common toolset')
    result['worker_profile'] = profile
    return result


def compatible_worker_routes(candidates, routes, bound):
    effective = {}
    for key, route in routes.items():
        try:
            effective[key] = effective_profile(route, bound)
        except _DisjointWorkerProfiles:
            continue
    if routes and not effective:
        raise _DisjointWorkerProfiles('Specialist and model worker profiles have no common toolset')
    return [candidate for candidate in candidates if (candidate.provider, candidate.model) in effective], effective


def select_worker(candidates, routes, task, bound):
    from plugins.mission_control.measured_delegation import _requirements
    from plugins.mission_control.specialists import ModelCapabilityRegistry
    from plugins.mission_control.worker_performance import WorkerPerformance, routing_performance

    requirements = _requirements(task)
    if not bound.get('evaluation') or not known_execution_environment(bound) or task.get('benchmark_scope'):
        return ModelCapabilityRegistry(candidates).select(**requirements)
    rows = WorkerPerformance.open_default().summaries(task['task_category'])
    indexed = {row['configuration_key']: routing_performance(row) for row in rows if row['routing_eligible']}
    decorated = []
    for candidate in candidates:
        key = configuration_key(bound, routes[(candidate.provider, candidate.model)])
        observation = indexed.get(key)
        decorated.append(replace(candidate, observed_score=observation['success_rate'], performance=observation)
                         if observation else candidate)
    # Observational records never enter benchmark cohorts. If no matching verified
    # observation exists, keep the backend's existing benchmark/capability fallback.
    if not any(candidate.performance for candidate in decorated):
        return ModelCapabilityRegistry(candidates).select(**requirements)
    requirements.update(category=None, benchmark_scope=None)
    return ModelCapabilityRegistry(decorated).select(**requirements)


def prepare_ordinary_route(task, config, bound):
    from plugins.mission_control.measured_delegation import _pool
    if config.get('backend') != 'nara-measured':
        raise ValueError('Outcome routing requires delegation.backend: nara-measured')
    candidates, routes = _pool((config.get('backends') or {}).get('nara-measured') or {})
    from plugins.mission_control.model_inventory import inventory_pool
    candidates, routes = inventory_pool(candidates, routes, bound.get('model_inventory'))
    candidates, effective = compatible_worker_routes(candidates, routes, bound)
    selected = select_worker(candidates, effective, task, bound)
    if selected is None:
        raise DelegationRouteError('No configured ordinary worker route satisfies this task')
    route = effective[(selected.provider, selected.model)]
    # Store a route identity/hash, not credentials or arbitrary provider overrides.
    result = {'ordinary_route': {'provider': selected.provider, 'model': selected.model},
            'ordinary_route_hash': digest(canonical(route)),
            'model_recommendation': selected.to_dict()}
    if bound.get('evaluation'):
        result['configuration_key'] = configuration_key(bound, route)
    else:
        from plugins.mission_control.specialist_scoped_routes import _config_hash
        result['routing_config_hash'] = _config_hash(config)
    return result


def frozen_ordinary_route(bound, config):
    from plugins.mission_control.measured_delegation import _pool
    from plugins.mission_control.specialist_scoped_routes import _config_hash
    if bound.get('evaluation'):
        validate_evaluation_config(bound)
    elif bound.get('routing_config_hash') != _config_hash(config):
        raise DelegationRouteError('Frozen worker routing configuration changed')
    _, routes = _pool((config.get('backends') or {}).get('nara-measured') or {})
    reference = bound['ordinary_route']
    key = (reference['provider'], reference['model'])
    if key not in routes:
        raise DelegationRouteError('Frozen ordinary worker route is unavailable')
    route = effective_profile(routes[key], bound)
    if digest(canonical(route)) != bound['ordinary_route_hash']:
        raise DelegationRouteError('Frozen ordinary worker route configuration changed')
    if bound.get('evaluation'):
        route['observation_context'] = {'version': 1, 'binding_token': bound['binding_token']}
    route['label'] = _label(bound)
    return route


def _label(bound):
    performance = (bound.get('model_recommendation') or {}).get('performance') or {}
    selected = bound.get('selected')
    specialist = f"{selected['source']}:{selected['specialist_id']}" if selected else 'No matching specialist'
    if performance.get('source') == 'ordinary-worker-outcomes':
        return (f"{specialist}; {performance['sample_count']} verified ordinary outcomes; "
                f"{performance['success_rate']:.1%} within matching configuration")
    return specialist + '; no matching ordinary outcome history'


def validate_evaluation_config(bound):
    evaluation = bound['evaluation']
    read_contract(evaluation)
    if (evaluation['config_hash'] != execution_fingerprint()
            or evaluation['runtime_hash'] != runtime_fingerprint()):
        raise DelegationRouteError('Outcome configuration/runtime changed; prepare a new tool call')
