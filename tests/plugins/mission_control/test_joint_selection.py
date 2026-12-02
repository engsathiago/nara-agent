"""The registered hook changes specialist/model only using independently verified ordinary outcomes."""

import json
from pathlib import Path

import pytest

from agent.delegation_provider import DelegationRouteError
from plugins.mission_control.joint_capabilities import effective_tools
from plugins.mission_control.measured_delegation import MeasuredDelegationProvider
from plugins.mission_control.specialist_bindings import canonical, digest, verified_bound_specialist
from plugins.mission_control.worker_performance import WorkerPerformance
from tests.plugins.mission_control.test_worker_outcomes import (
    outcome_profile as base_fixture, observation, emit, host_environment,
)


GOAL_A = 'planilha dashboard métricas implementação'
GOAL_B = 'engenharia automação implementação métricas'
GOAL_C = 'pesquisa fontes leitura métricas dashboard'


def host_snapshot(toolsets=None):
    groups = toolsets if toolsets is not None else {'terminal': ['terminal'], 'file': ['read_file', 'write_file']}
    tools = sorted({tool for names in groups.values() for tool in names})
    caps = {'version': 1, 'status': 'known', 'role': 'leaf', 'tools': tools,
            'toolsets': groups, 'default_tools': tools}
    caps['sha256'] = digest(canonical(caps))
    env = host_environment()
    env['version'] = 2
    env['components']['capabilities_sha256'] = caps['sha256']
    env['sha256'] = digest(canonical(env['components']))
    caps['environment_sha256'] = env['sha256']
    return env, caps


@pytest.fixture
def joint_profile(tmp_path, monkeypatch):
    home, catalog, hook, config = base_fixture.__wrapped__(tmp_path, monkeypatch)
    agents = []
    commands = []
    for key, name, goal, summary in (
            ('builder', 'Planilha Dashboard', GOAL_A, GOAL_A),
            ('engineer', 'Engenharia Automação', GOAL_B, 'Implementação de métricas para dashboard'),
            ('reader', 'Pesquisa Fontes', GOAL_C, GOAL_C)):
        agents.append({'id': key, 'nome': name, 'categoria': 'métricas', 'pedido': goal, 'resumo': summary})
        commands.append({'name': key, 'instructions': 'ONLY-' + key.upper() + '-INSTRUCTIONS'})
    catalog.agents_path.write_text(json.dumps({'agents': agents}))
    catalog.commands_path.write_text(json.dumps({'commands': commands}))
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles'] = {
        'legiao:builder': {'version': 1, 'toolsets': ['terminal'], 'max_iterations': 4},
        'legiao:engineer': {'version': 1, 'toolsets': ['terminal', 'file'], 'max_iterations': 4},
        'legiao:reader': {'version': 1, 'toolsets': ['file'], 'max_iterations': 4}}
    routes = config['delegation']['backends']['nara-measured']['routes']
    routes[1]['worker_profile']['toolsets'] = ['terminal', 'file']
    (home / 'config.yaml').write_text(json.dumps(config))
    return home, catalog, hook, config


def prepare(profile, call, goal=GOAL_A, *, minimum=0, required=('terminal',), snapshot=None, category='metrics', **task_fields):
    _, _, hook, config = profile
    env, caps = snapshot or host_snapshot()
    task = {'goal': goal, 'context': 'normal input', 'min_context': minimum, **task_fields}
    if required is not None:
        task['required_tools'] = list(required)
    if category is not None:
        task['task_category'] = category
    directive = hook(tool_name='delegate_task', session_id='parent', tool_call_id=call,
                     execution_environment=env, execution_capabilities=caps, args={'tasks': [task]})
    assert directive['action'] == 'modify', directive
    prepared = {**directive['args']['tasks'][0], 'index': 0}
    route = MeasuredDelegationProvider().route_task(prepared, config['delegation'])
    return prepared, route, env, caps


def run(profile, call, goal=GOAL_A, *, minimum=0, answer='42', **kwargs):
    task, route, env, caps = prepare(profile, call, goal, minimum=minimum, **kwargs)
    event = observation(task, route, call, answer=answer, environment=env)
    event['execution_capabilities'] = caps
    tools = sorted(effective_tools(route, caps))
    event['runtime']['tools'] = tools
    event['runtime']['callable_surface'] = {'status': 'known', 'tools': tools, 'tools_schema_sha256': 'b' * 64}
    event['route']['attempts'][0]['tools'] = tools
    emit(event, 'start')
    emit(event, 'stop')
    return task, route, event


def bound(task):
    return verified_bound_specialist(task['delegation_binding'], task)


def test_verified_pair_changes_specialist_and_model_on_next_mission(joint_profile):
    first, route, _ = run(joint_profile, 'first', answer='0')
    assert bound(first)['selected']['specialist_id'] == 'builder' and route['model'] == 'small'
    second, route, _ = run(joint_profile, 'second', GOAL_B, minimum=64000)
    assert bound(second)['selected']['specialist_id'] == 'engineer' and route['model'] == 'large'
    assert len(WorkerPerformance.open_default().summaries('metrics')) == 2
    third, route, _, _ = prepare(joint_profile, 'third')
    selected = bound(third)
    assert selected['selected']['specialist_id'] == 'engineer' and route['model'] == 'large'
    assert selected['joint_decision']['basis'] == 'verified_joint_outcomes'
    assert selected['joint_decision']['chosen']['performance']['evidence_result_count'] == 1
    assert 'ONLY-ENGINEER-INSTRUCTIONS' in third['context']
    assert 'ONLY-BUILDER-INSTRUCTIONS' not in third['context'] and 'ONLY-READER-INSTRUCTIONS' not in third['context']
    assert any(row['specialist_id'] == 'reader' and row['reason'] == 'required_tools_unavailable'
               for row in selected['joint_decision']['excluded'])
    replay, replay_route, _, _ = prepare(joint_profile, 'first')
    assert bound(replay)['selected']['specialist_id'] == 'builder' and replay_route['model'] == 'small'


def test_no_history_keeps_legacy_decision_and_abstains_when_unrelated(joint_profile):
    from plugins.mission_control.specialists import SpecialistResolver
    expected = SpecialistResolver.open_default().resolve(GOAL_A)['selected']
    task, _, _, _ = prepare(joint_profile, 'cold', GOAL_A)
    assert canonical(bound(task)['selected']) == canonical(expected)
    assert bound(task)['joint_decision']['basis'] == 'legacy_fallback'
    unrelated, _, _, _ = prepare(joint_profile, 'unrelated', 'Reply HELLO')
    assert bound(unrelated)['selected'] is None
    assert unrelated['context'] == 'normal input'


def test_incompatible_top_specialist_is_filtered_without_aborting_other_pairs(joint_profile):
    task, route, _, _ = prepare(joint_profile, 'filter-reader', GOAL_C)
    receipt = bound(task)['joint_decision']
    assert receipt['basis'] == 'capability_filtered_fallback'
    assert bound(task)['selected'] is None  # Remaining builder/engineer lexical scores tie.
    assert route['model'] == 'small'
    assert any(row['specialist_id'] == 'reader' for row in receipt['excluded'])


def test_required_tools_work_without_evaluator_and_direct_backend_cannot_ignore_them(joint_profile):
    task, route, _, _ = prepare(joint_profile, 'constraint-only', category=None)
    assert 'evaluation' not in bound(task) and 'observation_context' not in route
    assert bound(task)['joint_decision']['chosen']['effective_tools'] == ['terminal']
    with pytest.raises(DelegationRouteError, match='host-prepared'):
        MeasuredDelegationProvider().route_task({'goal': GOAL_A, 'required_tools': ['terminal']}, joint_profile[3]['delegation'])
    changed = {**task, 'required_tools': ['write_file']}
    with pytest.raises(DelegationRouteError, match='binding'):
        MeasuredDelegationProvider().route_task(changed, joint_profile[3]['delegation'])


@pytest.mark.parametrize('field', ['prompt', 'artifact', 'environment'])
def test_stale_or_corrupt_pair_loses_its_specialist_advantage(joint_profile, field):
    run(joint_profile, 'learn-a', answer='0')
    learned, _, _ = run(joint_profile, 'learn-b', GOAL_B, minimum=64000)
    _home, catalog, _, _ = joint_profile
    snapshot = None
    if field == 'prompt':
        content = json.loads(catalog.commands_path.read_text())
        content['commands'][1]['instructions'] = 'NEW-ENGINEER-PROMPT'
        catalog.commands_path.write_text(json.dumps(content))
    elif field == 'artifact':
        from plugins.mission_control.artifacts import ArtifactStore
        records = WorkerPerformance.open_default().summaries('metrics')
        result_id = next(row for row in records if row['model'] == 'large')['evidence_results'][0]['result_artifact_id']
        artifact = ArtifactStore.open_default().get('ordinary', result_id)
        Path(artifact.location).write_text('{}')
    else:
        env, caps = host_snapshot()
        env['components']['prefill_sha256'] = digest('different-parent')
        env['sha256'] = digest(canonical(env['components']))
        caps['environment_sha256'] = env['sha256']
        snapshot = (env, caps)
    task, route, _, _ = prepare(joint_profile, 'after-change', snapshot=snapshot)
    assert bound(task)['selected']['specialist_id'] == 'builder' and route['model'] == 'small'
    assert bound(learned)['selected']['specialist_id'] == 'engineer'


def test_scoped_joint_uses_same_pair_selection_and_filters_file_only_specialist(joint_profile):
    home, _, _, config = joint_profile
    config['delegation']['backends']['nara-measured']['scoped_terminal'] = {
        'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/scoped.sock'}
    routes = config['delegation']['backends']['nara-measured']['routes']
    routes[0]['capabilities']['context_window'] = 64000
    routes[1]['capabilities']['context_window'] = 128000
    (home / 'config.yaml').write_text(json.dumps(config))
    modes = {'execution': 'scoped_terminal', 'memory_ids': ['only-record']}
    run(joint_profile, 'scoped-a', answer='0', **modes)
    run(joint_profile, 'scoped-b', GOAL_B, minimum=128000, **modes)
    task, route, _, _ = prepare(joint_profile, 'scoped-next', **modes)
    assert route['scoped_execution']['memory_ids'] == ['only-record']
    assert bound(task)['selected']['specialist_id'] == 'engineer' and route['model'] == 'large'
    assert route['worker_profile']['toolsets'] == ['terminal']


def test_missing_required_tool_in_observed_worker_never_earns_reputation(joint_profile):
    task, route, env, caps = prepare(joint_profile, 'tool-disappeared')
    event = observation(task, route, 'tool-disappeared', environment=env)
    event['execution_capabilities'] = caps
    event['runtime']['tools'] = ['read_file']
    event['runtime']['callable_surface'] = {'status': 'known', 'tools': ['read_file'], 'tools_schema_sha256': 'b' * 64}
    event['route']['attempts'][0]['tools'] = ['read_file']
    emit(event, 'start')
    emit(event, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics') == []


def test_all_specialists_unavailable_abstains_to_a_capable_generic_worker(joint_profile):
    home, _, _, config = joint_profile
    profiles = config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles']
    for profile in profiles.values():
        profile['toolsets'] = ['file']
    (home / 'config.yaml').write_text(json.dumps(config))
    task, route, _, _ = prepare(joint_profile, 'generic')
    assert bound(task)['selected'] is None and route['model'] == 'small'
    assert bound(task)['joint_decision']['basis'] == 'capability_filtered_fallback'
    assert 'ONLY-' not in task['context']


def test_structurally_malformed_profile_and_unknown_host_do_not_silently_fallback(joint_profile):
    home, _, hook, config = joint_profile
    args = {'tasks': [{'goal': GOAL_A, 'required_tools': ['terminal']}]}
    unknown = hook(tool_name='delegate_task', session_id='parent', tool_call_id='unknown', args=args)
    assert unknown['action'] == 'error' and 'known host' in unknown['message']
    config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles']['legiao:reader']['max_iterations'] = 0
    (home / 'config.yaml').write_text(json.dumps(config))
    env, caps = host_snapshot()
    malformed = hook(tool_name='delegate_task', session_id='parent', tool_call_id='malformed', args=args,
                     execution_environment=env, execution_capabilities=caps)
    assert malformed['action'] == 'error' and 'max_iterations' in malformed['message']


def test_deferred_required_tool_needs_actual_child_surface_and_observed_bridge(joint_profile):
    task, route, env, caps = prepare(joint_profile, 'deferred')
    event = observation(task, route, 'deferred', environment=env)
    event['execution_capabilities'] = caps
    event['runtime'].update(tools=['tool_call'], callable_surface={
        'status': 'known', 'tools': ['terminal'], 'tools_schema_sha256': 'c' * 64})
    event['route']['attempts'][0]['tools'] = ['tool_call']
    emit(event, 'start')
    emit(event, 'stop')
    assert WorkerPerformance.open_default().summaries('metrics')[0]['success_rate'] == 1


def test_scoped_terminal_does_not_inherit_normal_terminal_process_manager(joint_profile):
    home, _, hook, config = joint_profile
    config['delegation']['backends']['nara-measured']['scoped_terminal'] = {
        'image': 'python@sha256:' + 'a' * 64, 'docker_host': 'unix:///tmp/scoped.sock'}
    (home / 'config.yaml').write_text(json.dumps(config))
    snapshot = host_snapshot({'terminal': ['terminal', 'process_manage'], 'file': ['read_file', 'write_file']})
    normal, _, _, _ = prepare(joint_profile, 'normal-process', required=('process_manage',), snapshot=snapshot)
    assert 'process_manage' in bound(normal)['joint_decision']['chosen']['effective_tools']
    env, caps = snapshot
    rejected = hook(tool_name='delegate_task', session_id='parent', tool_call_id='scoped-process',
        execution_environment=env, execution_capabilities=caps, args={'tasks': [{
            'goal': GOAL_A, 'task_category': 'metrics', 'execution': 'scoped_terminal',
            'memory_ids': ['assigned-memory'], 'required_tools': ['process_manage']}]})
    assert rejected['action'] == 'error' and 'required capabilities' in rejected['message']
    accepted, _, _, _ = prepare(joint_profile, 'scoped-terminal', snapshot=snapshot,
        execution='scoped_terminal', memory_ids=['assigned-memory'])
    assert bound(accepted)['joint_decision']['chosen']['effective_tools'] == ['terminal']
