"""Apply verified category measurements at the existing core child-creation seam."""

import copy
import re

from agent.delegation_provider import DelegationProvider, DelegationRouteError, ROUTE_KEYS
from agent.model_metadata import MINIMUM_CONTEXT_LENGTH
from plugins.mission_control.specialists import ModelCandidate, ModelCapabilityRegistry
from plugins.mission_control.specialist_bindings import verified_bound_specialist


_CAPABILITIES = {'supports_tools', 'supports_vision', 'supports_reasoning', 'context_window'}


def _candidate(route):
    for name in ('provider', 'model'):
        value = route.get(name)
        if not isinstance(value, str) or not value.strip() or value != value.strip() or len(value) > 200:
            raise DelegationRouteError(f'nara-measured routes require a nonempty {name}')
    capabilities = route.get('capabilities', {})
    if not isinstance(capabilities, dict) or set(capabilities) - _CAPABILITIES:
        raise DelegationRouteError('nara-measured capabilities contain unsupported fields')
    for name in ('supports_tools', 'supports_vision', 'supports_reasoning'):
        if capabilities.get(name) is not None and type(capabilities[name]) is not bool:
            raise DelegationRouteError(f'nara-measured capability {name} must be boolean or null')
    context = capabilities.get('context_window', 0)
    if type(context) is not int or not 0 <= context <= 8_000_000:
        raise DelegationRouteError('nara-measured context_window must be a nonnegative integer up to 8000000')
    return ModelCandidate(route['provider'], route['model'], capabilities.get('supports_tools') is True,
                          capabilities.get('supports_vision'), capabilities.get('supports_reasoning'), context)


def _pool(settings):
    routes = settings.get('routes')
    if not isinstance(routes, list) or not 1 <= len(routes) <= 32:
        raise DelegationRouteError('Configure 1-32 routes in delegation.backends.nara-measured.routes')
    candidates, indexed = [], {}
    for route in routes:
        if not isinstance(route, dict) or set(route) - ((ROUTE_KEYS - {'profile', 'label', 'scoped_execution', 'observation_context'}) | {'capabilities', 'catalog'}):
            raise DelegationRouteError('nara-measured route fields are invalid; profile routes are not supported')
        if route.get('catalog', 'provider') not in {'provider', 'ollama'}:
            raise DelegationRouteError('route.catalog must be provider or ollama')
        candidate = _candidate(route)
        key = (candidate.provider, candidate.model)
        if key in indexed:
            raise DelegationRouteError('nara-measured routes must have distinct provider/model identities')
        indexed[key] = {key: copy.deepcopy(value) for key, value in route.items() if key in ROUTE_KEYS}
        candidates.append(candidate)
    return candidates, indexed


def _requirements(task):
    category = task.get('task_category')
    if category is not None and (not isinstance(category, str) or not re.fullmatch(r'[a-z][a-z0-9_.-]{0,119}', category)):
        raise DelegationRouteError('task_category must be an exact lowercase benchmark category')
    scope = task.get('benchmark_scope')
    if scope is not None and (category is None or not isinstance(scope, str) or not re.fullmatch(r'[0-9a-f]{64}', scope)):
        raise DelegationRouteError('benchmark_scope requires a task_category and its 64-character cohort hash')
    vision = task.get('requires_vision', False)
    context = task.get('min_context', 0)
    if type(vision) is not bool or type(context) is not int or not 0 <= context <= 8_000_000:
        raise DelegationRouteError('requires_vision must be boolean and min_context a nonnegative bounded integer')
    # Scoped workers construct a full AIAgent after the container starts. Exclude
    # declared windows the agent would reject before allocating that container.
    if task.get('execution') in ('scoped_terminal', 'scoped_workspace'):
        context = max(context, MINIMUM_CONTEXT_LENGTH)
    return {'requires_tools': True, 'requires_vision': vision, 'min_context': context,
            'category': category, 'benchmark_scope': scope}


def scoped_context_failure(candidates, task):
    """Explain a proved context mismatch without guessing about other exclusions."""
    if task.get('execution') not in ('scoped_terminal', 'scoped_workspace') or not candidates:
        return None
    minimum = _requirements(task)['min_context']
    if all(candidate.context_window < minimum for candidate in candidates):
        return (f'All configured scoped models declare context below the {minimum:,}-token minimum '
                'for this task; choose a local model with enough served context')
    return None


class MeasuredDelegationProvider(DelegationProvider):
    def prepare_workspace(self, request, config):
        from plugins.mission_control.worker_deliveries import prepare_workspace
        return prepare_workspace(request, config)

    def commit_workspace_delivery(self, request, config):
        from plugins.mission_control.worker_deliveries import commit_workspace_delivery
        return commit_workspace_delivery(request, config)

    @property
    def name(self):
        return 'nara-measured'

    @property
    def display_name(self):
        return 'Nara measured routing'

    @property
    def summary(self):
        return 'Choose each child model from configured routes using verified category results.'

    @property
    def route_keys(self):
        return ('capabilities', 'catalog')

    def task_parameters(self, config):
        from plugins.mission_control.specialist_scoped_routes import scoped_parameters

        # Measurement history never changes the cached tool schema within a session.
        return {
            'required_tools': {'type': 'array', 'items': {'type': 'string', 'minLength': 1, 'maxLength': 128},
                               'minItems': 1, 'maxItems': 64, 'uniqueItems': True,
                               'description': 'Exact tool names required for this task; narrowed profiles must supply all. Requires a known host capability snapshot.'},
            'task_category': {'type': 'string', 'description': 'Exact task category for configured independent evaluation or benchmarks; omit when unknown.'},
            'benchmark_scope': {'type': 'string', 'description': 'Optional exact frozen benchmark cohort hash.'},
            'requires_vision': {'type': 'boolean', 'description': 'Whether this task requires a vision model.'},
            'min_context': {'type': 'integer', 'minimum': 0, 'maximum': 8_000_000,
                            'description': 'Minimum required model context capacity.'},
            **scoped_parameters(self.settings(config)),
        }

    def description(self, config):
        scoped = (' Scoped terminal tasks require joined/inline execution (for example CLI one-shot); '
                  'background execution and image inputs are unsupported.'
                  if self.settings(config).get('scoped_terminal') is not None else '')
        return ('Nara chooses a configured model for each new child using verified task-category measurements. '
                'Supply task_category only when known, plus vision/context requirements. '
                'Without comparable measurements, selection uses configured capabilities. '
                'This does not change the model of an already running child.' + scoped)

    def route_task(self, task, config):
        from plugins.mission_control.specialist_scoped_routes import frozen_scoped_route, scoped_request

        from plugins.mission_control.joint_capabilities import required_tools
        required_tools(task)
        if task.get('required_tools') is not None and not task.get('delegation_binding'):
            raise DelegationRouteError('required_tools requires a host-prepared delegation binding')
        if scoped_request(task):
            bound = verified_bound_specialist(task.get('delegation_binding'), task)
            return frozen_scoped_route(bound, config)
        if task.get('delegation_binding'):
            bound = verified_bound_specialist(task['delegation_binding'], task)
            if bound.get('ordinary_route'):
                from plugins.mission_control.worker_routing import frozen_ordinary_route
                return frozen_ordinary_route(bound, config)
        from plugins.mission_control.model_inventory import inventory_settings
        if inventory_settings(config) is not None:
            raise DelegationRouteError('Inventory routing requires a host-prepared delegation binding')
        candidates, routes = _pool(self.settings(config))
        requirements = _requirements(task)
        selected = ModelCapabilityRegistry(candidates).select(**requirements)
        if selected is None:
            raise DelegationRouteError('No configured nara-measured route satisfies this task; revise requirements or routes')
        route = routes[(selected.provider, selected.model)]
        if task.get('delegation_binding') is not None:
            bound = verified_bound_specialist(task['delegation_binding'], task)
            profile = bound['operator_profile']
            existing = route.get('worker_profile')
            if existing is not None:
                from tools.delegate_tool_routes import _worker_profile
                current = _worker_profile(existing)
                profile = {'version': 1, 'toolsets': [name for name in profile['toolsets']
                           if name in current['toolsets']],
                           'max_iterations': min(profile['max_iterations'], current['max_iterations'])}
                if not profile['toolsets']:
                    raise DelegationRouteError('Specialist and model worker profiles have no common toolset')
            route['worker_profile'] = profile
            route['label'] = f"{bound['selected']['source']}:{bound['selected']['specialist_id']} sha256={bound['selected']['prompt_hash']}"
        performance = selected.performance
        if performance and not task.get('delegation_binding'):
            route['label'] = (f"{selected.model}: {performance['success_rate']:.1%} verified in "
                              f"{performance['category']} ({performance['sample_count']} samples; "
                              f"cohort {performance['benchmark_scope']})")
        elif not task.get('delegation_binding'):
            route['label'] = f'{selected.model}: configured capabilities; no comparable category measurement'
        return route


def measured_candidates(delegation):
    """Share the backend's validated capability pool with planning and resolver surfaces."""
    candidates, _ = _pool(MeasuredDelegationProvider().settings(delegation))
    return candidates


def scoped_worker_profile(route, bound, config):
    from tools.delegate_tool_routes import _worker_profile

    ceiling = config.get('max_iterations', 8)
    if type(ceiling) is not int or ceiling < 1:
        raise DelegationRouteError('Scoped delegation max_iterations must be a positive integer')
    limits = [8, ceiling]
    for configured, specialist in ((bound.get('operator_profile'), True), (route.get('worker_profile'), False)):
        if configured is not None:
            profile = _worker_profile(configured)
            if 'terminal' not in profile['toolsets']:
                if specialist:
                    raise DelegationRouteError('Scoped specialist profile must permit terminal')
                return None
            limits.append(profile['max_iterations'])
    return {'version': 1, 'toolsets': ['terminal'], 'max_iterations': min(limits)}
