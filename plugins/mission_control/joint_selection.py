"""Select a verified specialist/model/profile combination at the native dispatch seam."""

import copy
from dataclasses import replace

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.joint_capabilities import effective_tools, required_tools, validate_capabilities
from plugins.mission_control.outcome_contracts import configuration_key
from plugins.mission_control.specialist_bindings import canonical, digest


def _identity(specialist):
    return (specialist['source'], specialist['specialist_id']) if specialist else None


def _profile_pool(profiles, routes):
    from tools.delegate_tool_routes import _worker_profile
    normalized = {label: _worker_profile(profile) for label, profile in profiles.items()}
    for route in routes.values():
        if route.get('worker_profile') is not None:
            route['worker_profile'] = _worker_profile(route['worker_profile'])
    return normalized


def _effective_route(route, bound, task, config, terminal):
    from plugins.mission_control.worker_routing import effective_profile
    if task.get('execution') == 'scoped_workspace':
        from plugins.mission_control.workspace_routing import workspace_route
        return workspace_route(route, bound, task, config)
    if task.get('execution') != 'scoped_terminal':
        left, right = bound.get('operator_profile'), route.get('worker_profile')
        if left and right and not set(left['toolsets']) & set(right['toolsets']):
            return None, 'specialist_route_profile_intersection_empty'
        return effective_profile(route, bound), None
    from plugins.mission_control.measured_delegation import scoped_worker_profile
    from plugins.mission_control.specialist_scoped_routes import _local_route
    if not _local_route(route):
        return None, 'scoped_backend_incompatible'
    if bound.get('operator_profile') and 'terminal' not in bound['operator_profile']['toolsets']:
        return None, 'scoped_specialist_without_terminal'
    profile = scoped_worker_profile(route, bound, config)
    if profile is None:
        return None, 'scoped_route_without_terminal'
    result = {key: value for key, value in route.items() if key in {'provider', 'model', 'base_url', 'api_mode'}}
    result.update(worker_profile=profile, scoped_execution={'version': 1, 'backend': 'ollama-local-terminal',
                  'memory_ids': copy.deepcopy(task['memory_ids']), 'terminal': terminal})
    return result, None


def _candidate_record(selected, model, route, key, tools, performance=None):
    return {'source': selected['source'] if selected else None,
            'specialist_id': selected['specialist_id'] if selected else None,
            'prompt_hash': selected['prompt_hash'] if selected else None,
            'provider': model.provider, 'model': model.model, 'configuration_key': key,
            'profile_hash': digest(canonical(route.get('worker_profile'))),
            'effective_tools_sha256': digest(canonical(sorted(tools))), 'effective_tool_count': len(tools),
            'performance': performance}


def _combinations(task, config, base, specialists, candidates, routes, profiles, capabilities):
    from plugins.mission_control.measured_delegation import _requirements
    from plugins.mission_control.specialist_scoped_routes import _terminal, scoped_request
    requirements = _requirements(task)
    scoped = task.get('execution') in ('scoped_terminal', 'scoped_workspace')
    if scoped:
        scoped_request(task)
    terminal = _terminal(config) if task.get('execution') == 'scoped_terminal' else None
    needed, eligible, excluded = required_tools(task), [], []
    for specialist in specialists:
        bound = {**base, 'selected': specialist}
        label = ':'.join(_identity(specialist)) if specialist else None
        if profiles.get(label) is not None:
            bound['operator_profile'] = profiles[label]
        for model in candidates:
            original = routes[(model.provider, model.model)]
            route, reason = _effective_route(original, bound, task, config, terminal)
            tools = effective_tools(route, capabilities) if route else set()
            inventory_row = next((item for item in (base.get('model_inventory') or {}).get('routes', [])
                                  if (item['provider'], item['model']) == (model.provider, model.model)), {})
            if (scoped and inventory_row.get('metadata', {}).get('remote')
                    and (not route or route.get('scoped_execution', {}).get('backend') != 'ollama-cloud-workspace')):
                reason = 'inventory_model_is_remote'
            reason = reason or _incompatibility(model, tools, needed, requirements)
            if reason:
                excluded.append({**_candidate_record(specialist, model, original, None, tools), 'reason': reason})
                continue
            key = configuration_key(bound, route) if bound.get('evaluation') else None
            eligible.append({'bound': bound, 'model': model, 'route': route, 'tools': tools,
                             'record': _candidate_record(specialist, model, route, key, tools)})
    return eligible, excluded


def _incompatibility(model, tools, needed, requirements):
    if not model.supports_tools or (requirements['requires_vision'] and model.supports_vision is not True):
        return 'model_modality_incompatible'
    if model.context_window < requirements['min_context']:
        return 'model_context_too_small'
    if not tools or not needed <= tools:
        return 'required_tools_unavailable'
    return None


def _legacy_choice(pool, resolver, decision, task):
    from plugins.mission_control.measured_delegation import _requirements
    from plugins.mission_control.specialists import ModelCapabilityRegistry
    available = {_identity(item['bound']['selected']) for item in pool}
    basis = 'legacy_fallback'
    if _identity(decision['selected']) not in available:
        decision = (resolver.resolve(task['goal'], category=task.get('task_category'),
                    allowed_specialists={identity for identity in available if identity is not None}) if resolver else decision)
        basis = 'capability_filtered_fallback'
    matching = [item for item in pool if _identity(item['bound']['selected']) == _identity(decision['selected'])]
    if not matching:
        return None, decision, basis
    selected = ModelCapabilityRegistry([item['model'] for item in matching]).select(**_requirements(task))
    winner = next(item for item in matching if item['model'].provider == selected.provider
                  and item['model'].model == selected.model)
    winner['model'] = selected
    return winner, decision, basis


def _historical(pool, task, base):
    if not base.get('evaluation') or task.get('benchmark_scope'):
        return []
    from plugins.mission_control.worker_performance import WorkerPerformance, routing_performance
    rows = WorkerPerformance.open_default().summaries(task['task_category'])
    indexed = {row['configuration_key']: routing_performance(row) for row in rows if row['routing_eligible']}
    measured = []
    for item in pool:
        specialist = item['bound']['selected']
        # Legacy competence may nominate a fallback; it cannot put an irrelevant
        # specialist into the verified-history competition.
        if specialist is not None and specialist['score'] < 0.4:
            continue
        performance = indexed.get(item['record']['configuration_key'])
        if performance:
            item['record']['performance'] = performance
            item['model'] = replace(item['model'], observed_score=performance['success_rate'], performance=performance)
            measured.append(item)
    return measured


def _rank(item):
    performance = item['record']['performance']
    cost, duration = performance.get('mean_cost_usd'), performance.get('mean_duration_ms')
    selected = item['bound']['selected']
    return (-performance['success_rate'], -performance['mean_score'], cost is None, cost or 0,
            duration is None, duration or 0, -(selected['score'] if selected else 0),
            _identity(selected) or ('', ''), item['model'].provider, item['model'].model)


def _freeze(winner, decision, basis, pool, excluded, config):
    from plugins.mission_control.specialist_scoped_routes import _config_hash
    bound, route, model = winner['bound'], winner['route'], winner['model']
    receipt = {'version': 1, 'basis': basis, 'chosen': {**winner['record'], 'effective_tools': sorted(winner['tools'])},
               'candidates': [item['record'] for item in pool], 'excluded': excluded,
               'reason': ('Selected the best observed ordinary outcome within eligible matching configurations'
                          if basis == 'verified_joint_outcomes' else
                          'Preserved legacy specialist selection and capability/benchmark model fallback within eligible combinations')}
    decision = {**decision, 'selected': bound['selected'], 'model': model.to_dict(),
                'decision_id': digest(canonical(receipt))[:24]}
    fields = {'joint_decision': receipt, 'model_recommendation': model.to_dict(),
              'routing_config_hash': _config_hash(config)}
    if bound.get('operator_profile') is not None:
        fields['operator_profile'] = bound['operator_profile']
    if bound.get('evaluation'):
        fields['configuration_key'] = winner['record']['configuration_key']
    if 'scoped_execution' in route:
        fields['scoped_route'] = route
        if route['scoped_execution'].get('version') == 2:
            fields['workspace_spec'] = copy.deepcopy(route['scoped_execution'])
    else:
        fields.update(ordinary_route={'provider': model.provider, 'model': model.model},
                      ordinary_route_hash=digest(canonical(route)))
    return decision, fields


def choose_joint(task, resolver, decision, profiles, config, base, capabilities):
    """No alternate executor: return the native route and specialist binding to freeze."""
    explicit = task.get('required_tools') is not None
    required_tools(task)
    active = config.get('backend') == 'nara-measured' and (base.get('evaluation') or base.get('model_inventory') or explicit)
    capabilities = validate_capabilities(capabilities, base.get('execution_environment')) if active else None
    eligible_mode = active and capabilities
    if not eligible_mode:
        if explicit:
            raise DelegationRouteError('required_tools requires nara-measured and known host execution capabilities')
        return None
    from plugins.mission_control.measured_delegation import _pool
    candidates, routes = _pool((config.get('backends') or {}).get('nara-measured') or {})
    from plugins.mission_control.model_inventory import inventory_pool
    candidates, routes = inventory_pool(candidates, routes, base.get('model_inventory'))
    profiles = _profile_pool(profiles, routes)
    specialists = resolver.lexical_candidates(task['goal']) if resolver else []
    if _identity(decision['selected']) not in {_identity(item) for item in specialists}:
        specialists.append(decision['selected'])
    pool, excluded = _combinations(task, config, base, specialists, candidates, routes, profiles, capabilities)
    from plugins.mission_control.model_inventory import inventory_exclusions
    excluded.extend(inventory_exclusions(base.get('model_inventory')))
    filtered_to_generic = not pool
    if not pool:
        decision = {**decision, 'selected': None}
        pool, skipped = _combinations(task, config, base, [None], candidates, routes, profiles, capabilities)
        excluded.extend(skipped)
        if not pool:
            from plugins.mission_control.measured_delegation import scoped_context_failure
            raise DelegationRouteError(scoped_context_failure(candidates, task)
                                       or 'No specialist/model/profile combination supplies the required capabilities')
    measured = _historical(pool, task, base)
    if measured:
        winner, basis = min(measured, key=_rank), 'verified_joint_outcomes'
    else:
        winner, decision, basis = _legacy_choice(pool, resolver, decision, task)
    if filtered_to_generic:
        basis = 'capability_filtered_fallback'
    if winner is None and decision['selected'] is None:
        generic, skipped = _combinations(task, config, base, [None], candidates, routes, profiles, capabilities)
        pool.extend(generic)
        excluded.extend(skipped)
        winner, decision, _ = _legacy_choice(generic, resolver, decision, task)
    if winner is None:
        raise DelegationRouteError('No fallback combination supplies the required capabilities')
    from plugins.mission_control.worker_exploration import propose_challenger
    result = _freeze(winner, decision, basis, pool, excluded, config)
    return propose_challenger(result, winner, pool, task, config, decision, excluded)
