"""Native sequential file handoff with controlled HTTP, Docker and private process grading.

Demonstrates integration and durable delivery, not LLM skill, parallel speedup or autonomous learning.
"""

import argparse
from contextlib import redirect_stdout
import copy
import hashlib
import json
import logging
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

from evals.automatic_exploration.http_fixture import model_server
from evals.workspace_handoff.fixtures import ControlledModels, MODELS, PARENT_ONLY, SPEC, configure, task, write

MISSION = 'workspace-handoff-mission'
SESSION = 'workspace-handoff-session'


def parent(db, url, session=SESSION):
    from run_agent import AIAgent
    return AIAgent(provider='custom', base_url=url, api_key='no-key-required', model='workspace-leader',
        session_db=db, session_id=session, platform='cli', max_iterations=4,
        enabled_toolsets=['file', 'terminal', 'delegation'], quiet_mode=True, skip_background_review=True,
        prefill_messages=[{'role': 'user', 'content': PARENT_ONLY}])


def create_mission(session, mission_id):
    from plugins.mission_control.contracts import Mission, MissionStatus
    from plugins.mission_control.store import MissionStore
    store = MissionStore.open_default()
    store.create(Mission(mission_id=mission_id, objective='Build and verify CSV to JSON importer',
                         completion_criteria=['verified source and private CSV cases']))
    store.transition(mission_id, MissionStatus.PLANNED)
    store.transition(mission_id, MissionStatus.RUNNING)
    store.bind_goal(mission_id, {'session_id': session})


def state(mission_id=MISSION):
    from plugins.mission_control.ledger import ExperienceLedger
    from plugins.mission_control.store import MissionStore
    mission = MissionStore.open_default().get(mission_id)
    events = ExperienceLedger.open_default().events(mission_id)
    return {'deliveries': copy.deepcopy(mission.worker_deliveries),
            'grades': [row for row in events if row['kind'] == 'worker.outcome.graded'],
            'artifact_count': len(mission.artifacts)}


def joined(conversation, identity):
    row = next(row for row in conversation['messages'] if row.get('role') == 'tool' and row.get('tool_call_id') == identity)
    return json.loads(row['content'])


def receipt(result):
    rows = result.get('results') or []
    if len(rows) != 1 or not isinstance(rows[0].get('workspace_delivery'), dict):
        raise ValueError('Native worker returned no unique sealed delivery: ' + json.dumps(result)[:3000])
    return rows[0]['workspace_delivery']


def run_stage(agent, models, index, source=None, *, identity=None, partial=False):
    identity = identity or f'workspace-stage-{index}'
    prepared = task(index, source)
    models.begin(prepared, identity, partial=partial)
    conversation = agent.run_conversation('Execute the next CSV importer artifact stage.')
    result = joined(conversation, identity)
    return {'call_id': identity, 'task': prepared, 'joined': result, 'delivery': receipt(result)}


def replay(agent, step, http, grades):
    before = {'requests': len(http), 'evaluations': len(grades), 'state': state()}
    result = json.loads(agent._invoke_tool('delegate_task', {'tasks': [step['task']]},
                                         'workspace-replay', tool_call_id=step['call_id']))
    return {'joined': result, 'new_http': len(http) - before['requests'],
            'new_evaluations': len(grades) - before['evaluations'], 'state_unchanged': state() == before['state']}


def rejected(agent, prepared, identity, http, grades):
    before = {'requests': len(http), 'evaluations': len(grades), 'state': state()}
    result = json.loads(agent._invoke_tool('delegate_task', {'tasks': [prepared]}, identity, tool_call_id=identity))
    return {'result': result, 'new_http': len(http) - before['requests'],
            'new_evaluations': len(grades) - before['evaluations'], 'state_unchanged': state() == before['state']}


def read_proofs():
    from plugins.mission_control.artifacts import ArtifactStore
    artifacts = ArtifactStore.open_default()
    proofs = []
    for event in state()['grades']:
        result = json.loads(artifacts.read_bytes(MISSION, event['payload']['result_artifact_id']))
        proofs.append({'result': result, 'evidence': [json.loads(artifacts.read_bytes(MISSION, identity))
                       for identity in result['evidence_artifact_ids']]})
    return proofs


def negative_cases(agent, db, url, models, steps, http, grades):
    from plugins.mission_control.artifacts import ArtifactStore
    from plugins.mission_control.store import MissionStore
    from plugins.mission_control.store_deliveries import revoke_delivery
    artifacts = ArtifactStore.open_default()
    source = steps[1]['delivery']
    row = next(row for row in source['files'] if row['path'] == 'converter.py')
    blob = Path(artifacts.get(MISSION, row['artifact_id']).location)
    raw = blob.read_bytes()
    try:
        blob.write_bytes(raw + b'\n# deliberate artifact corruption\n')
        tampered = rejected(agent, task(2, source), 'tampered-source', http, grades)
    finally:
        blob.write_bytes(raw)
    before_partial = len(grades)
    partial = run_stage(agent, models, 1, steps[0]['delivery'], identity='partial-output', partial=True)
    partial['new_evaluations'] = len(grades) - before_partial
    partial_denied = rejected(agent, task(2, partial['delivery']), 'partial-source', http, grades)
    foreign_session, foreign_mission = 'foreign-session', 'foreign-mission'
    db.ensure_session(foreign_session, source='cli')
    create_mission(foreign_session, foreign_mission)
    foreign = parent(db, url, foreign_session)
    try:
        foreign._build_system_prompt()
        cross_mission = rejected(foreign, task(2, source), 'foreign-source', http, grades)
    finally:
        foreign.close()
    revoke_delivery(MissionStore.open_default(), MISSION, source['delivery_id'])
    revoked = rejected(agent, task(2, source), 'revoked-source', http, grades)
    return {'tampered': tampered, 'partial': partial, 'partial_denied': partial_denied,
            'cross_mission': cross_mission, 'revoked': revoked}


def execute(home, url, models, http, report):
    from agent.conversation_loop import _restore_or_build_system_prompt
    from nara_cli import lifecycle
    from nara_state import SessionDB
    from plugins.mission_control.learning_runner import ProcessEvaluator
    original, grade = lifecycle.invoke_hook, ProcessEvaluator.__call__
    hooks, evaluations = [], []
    report.update(execution_hooks=hooks, evaluator_calls=evaluations)
    def observe(name, *args, **kwargs):
        if name == 'subagent_execution':
            hooks.append(copy.deepcopy(kwargs))
        return original(name, *args, **kwargs)
    def evaluate(self, candidate, case):
        evaluations.append(copy.deepcopy(case))
        return grade(self, candidate, case)
    db = SessionDB(db_path=home / 'state.db')
    db.ensure_session(SESSION, source='cli')
    create_mission(SESSION, MISSION)
    agent = parent(db, url)
    try:
        with patch.object(lifecycle, 'invoke_hook', side_effect=observe), patch.object(ProcessEvaluator, '__call__', evaluate):
            steps = [run_stage(agent, models, 0)]
            steps.append(run_stage(agent, models, 1, steps[-1]['delivery']))
            agent.close()
            agent = parent(db, url)
            agent._build_system_prompt()
            _restore_or_build_system_prompt(agent, None, db.get_messages_as_conversation(SESSION))
            restarted_replay = replay(agent, steps[-1], http, evaluations)
            steps.append(run_stage(agent, models, 2, steps[-1]['delivery']))
            before_negatives = state()
            proofs = read_proofs()
            normal_replay = replay(agent, steps[-1], http, evaluations)
            negatives = negative_cases(agent, db, url, models, steps, http, evaluations)
        from evals.scoped_memory_workers.routed_live import _office_state
        return {'steps': steps, 'restarted_replay': restarted_replay, 'replay': normal_replay,
                'verified_before_negatives': before_negatives, 'proofs': proofs,
                'negatives': negatives, 'office': _office_state(MISSION)}
    finally:
        agent.close()
        db.close()


def checks(report):
    stages = report['steps']
    replays = [report['replay'], report['restarted_replay']]
    negative = report['negatives']
    rejected_rows = [negative[key] for key in ('tampered', 'partial_denied', 'cross_mission', 'revoked')]
    return {'three_distinct_models': {row['model'] for row in report['observations']} == set(MODELS),
            'distinct_producer_authority': len({row['delivery']['identity']['worker_id'] for row in stages}) == 3
                and len({row['delivery']['manifest_artifact_id'] for row in stages}) == 3,
            'three_completed_deliveries': len(stages) == 3 and all(row['delivery']['status'] == 'completed' for row in stages),
            'handoff_chain': all(stages[index - 1]['delivery']['delivery_id'] in stages[index]['delivery']['input_delivery_ids']
                                 for index in (1, 2)),
            'three_independent_grades': len(report['proofs']) == 3 and all(row['result']['score'] == 1 for row in report['proofs']),
            'private_oracle_evaluated': all(row['evidence'] and row['evidence'][0]['oracle_received'] for row in report['proofs']),
            'replay_no_work_or_receipts': all(row['new_http'] == row['new_evaluations'] == 0 and row['state_unchanged'] for row in replays),
            'invalid_inputs_block_before_inference': all(row['new_http'] == row['new_evaluations'] == 0
                and row['state_unchanged'] and ('error' in json.dumps(row['result']).lower()) for row in rejected_rows),
            'partial_not_complete_or_graded': negative['partial']['delivery']['status'] == 'partial'
                and negative['partial']['new_evaluations'] == 0,
            'owned_containers_removed': report['remaining_containers'] == 0}


def run(output, image, docker_host):
    output.mkdir(parents=True, exist_ok=False)
    home = output / 'profile'
    home.mkdir()
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION='1')
    models = ControlledModels()
    report = {'controlled_http': True, 'metadata_simulated': True, 'real_llm_calls': 0, 'learning_gain_measured': False,
              'cross_session_new_identity_supported': False, 'restart_same_session': True,
              'runtime_commit': subprocess.check_output(['git', 'rev-parse', 'HEAD'], text=True, timeout=15).strip(),
              'harness_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'image': image, 'docker_host': docker_host}
    try:
        with model_server(models.reply, [*MODELS, 'workspace-leader']) as (url, http):
            report.update(http=http, observations=models.observations)
            configure(home, url, image, docker_host)
            from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
            TemporalMemoryStore(home / 'memories' / 'nara-temporal.db').add(json.dumps(SPEC),
                memory_id='csv-public-request', layer='semantic', source_type='fixture',
                source_ref='workspace-handoff-public-request', status='active')
            report.update(execute(home, url, models, http, report))
        from evals.scoped_memory_workers.routed import _remaining
        rows = [row for step in [*report['steps'], report['negatives']['partial']] for row in step['joined'].get('results', [])]
        report['remaining_containers'] = _remaining(docker_host, rows)
        report['checks'] = checks(report)
        report['fixture_passed'] = all(report['checks'].values())
    except Exception as exc:
        logging.exception('Workspace handoff controlled fixture failed')
        report.update(error=f'{type(exc).__name__}: {exc}', fixture_passed=False)
    write(output / 'result.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--image', required=True)
    parser.add_argument('--docker-host', required=True)
    args = parser.parse_args()
    with redirect_stdout(sys.stderr):
        result = run(args.output.resolve(), args.image, args.docker_host)
    print(json.dumps({'fixture_passed': result['fixture_passed'], 'checks': result.get('checks'), 'error': result.get('error')}, indent=2))
    raise SystemExit(0 if result['fixture_passed'] else 1)
