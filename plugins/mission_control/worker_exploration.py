"""Prepare bounded paired exploration inside the existing native delegation call."""

import copy
import math
import re
import secrets

from plugins.mission_control.specialist_bindings import canonical, digest
from plugins.mission_control.store import MissionStore


def configured_exploration(task, config):
    entries = ((config.get('backends') or {}).get('nara-measured') or {}).get('exploration') or {}
    if not isinstance(entries, dict):
        raise ValueError('exploration must map task categories to permanent policies')
    value = entries.get(task.get('task_category'))
    if value is None:
        return None
    if (not isinstance(value, dict) or set(value) != {'version', 'max_fraction', 'max_challengers'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['max_fraction']) not in (int, float) or not math.isfinite(value['max_fraction'])
            or not 0 < value['max_fraction'] < 1
            or type(value['max_challengers']) is not int or not 1 <= value['max_challengers'] <= 100):
        raise ValueError('exploration requires version 1, fraction strictly between 0 and 1 and 1-100 challengers')
    return copy.deepcopy(value)


def propose_challenger(result, winner, pool, task, config, decision, excluded):
    policy = configured_exploration(task, config)
    if policy is None:
        return result
    _, fields = result
    fields['exploration'] = {'version': 1, 'status': 'unavailable', 'reason': 'scoped_evaluated_task_required'}
    if task.get('execution') != 'scoped_terminal' or not winner['bound'].get('evaluation') or task.get('benchmark_scope'):
        return result
    route = winner['route']
    image = route['scoped_execution']['terminal']['image']
    if not re.search(r'@sha256:[0-9a-f]{64}$', image):
        fields['exploration']['reason'] = 'digest_pinned_image_required'
        return result
    possible = [item for item in pool if item['record']['configuration_key'] != winner['record']['configuration_key']
                and item['record']['performance'] is None and item['tools'] == winner['tools']
                and item['route']['worker_profile'] == route['worker_profile']
                and (item['bound']['selected'] is None or item['bound']['selected']['score'] >= 0.4)]
    if not possible:
        fields['exploration']['reason'] = 'no_unmeasured_comparable_combination'
        return result
    challenger = min(possible, key=lambda item: (item['model'].provider, item['model'].model,
                     canonical(item['bound']['selected'] and {key: item['bound']['selected'][key]
                               for key in ('source', 'specialist_id', 'prompt_hash')})))
    from plugins.mission_control.joint_selection import _freeze
    selected, frozen = _freeze(challenger, decision, 'automatic_exploration', pool, excluded, config)
    fields['_exploration_proposal'] = {'decision': selected, 'fields': frozen, 'policy': policy}
    return result


def expand_comparisons(prepared, bindings, original_tasks, resolver, session_id, tool_call_id):
    from plugins.mission_control.specialist_dispatch import _specialist
    for index, bound in enumerate(list(bindings)):
        proposal = bound.pop('_exploration_proposal', None) if bound else None
        if proposal is None:
            continue
        if not session_id or not tool_call_id:
            bound['exploration']['reason'] = 'stable_call_identity_required'
            continue
        original = original_tasks[index]
        pair_id = digest(canonical([session_id, tool_call_id, index]))
        candidate = proposal['fields']
        plan = {'version': 1, 'id': pair_id, 'input': original, 'rubric_hash': bound['evaluation']['rubric_hash'],
                'control_key': bound['configuration_key'], 'challenger_key': candidate['configuration_key'],
                'execution_environment': bound['execution_environment'], 'policy': proposal['policy']}
        policy = proposal['policy']
        store = MissionStore.open_default()
        current_policy = store.get(bound['evaluation']['mission_id']).worker_exploration.get('policy')
        if current_policy is not None and current_policy != {key: policy[key] for key in ('max_fraction', 'max_challengers')}:
            bound['exploration']['reason'] = 'mission_exploration_policy_conflict'
            continue
        receipt = store.reserve_worker_comparison(bound['evaluation']['mission_id'],
            reservation_id=pair_id, parent_session_id=session_id, tool_call_id=tool_call_id, task_index=index,
            plan_sha256=digest(canonical(plan)), max_fraction=policy['max_fraction'], max_challengers=policy['max_challengers'],
            participant_configuration_keys=[bound['configuration_key'], candidate['configuration_key']])
        bound['exploration'] = receipt
        if receipt['status'] != 'reserved':
            continue
        task = copy.deepcopy(original)
        challenger = {**_specialist(task, resolver, proposal['decision']),
                      **{key: copy.deepcopy(bound[key]) for key in ('evaluation', 'dispatch_settings', 'execution_environment', 'execution_capabilities')},
                      **candidate, 'exploration': receipt}
        if bound.get('model_inventory') is not None:
            challenger['model_inventory'] = copy.deepcopy(bound['model_inventory'])
        task['delegation_binding'] = secrets.token_hex(24)
        challenger['binding_token'] = task['delegation_binding']
        metadata = {'version': 1, 'id': pair_id, 'source_task_index': index,
                    'original_context_sha256': digest(original.get('context') or '')}
        for role, participant in (('control', bound), ('challenger', challenger)):
            participant['scoped_route']['execution_pair'] = {**metadata, 'role': role}
        prepared['tasks'].append(task)
        bindings.append(challenger)
