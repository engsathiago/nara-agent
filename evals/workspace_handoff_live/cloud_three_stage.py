"""Three distinct real cloud workers through one native scoped workspace mission."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from dotenv import dotenv_values

from agent.secret_scope import reset_secret_scope, set_secret_scope
from evals.automatic_exploration.http_fixture import model_server
from evals.workspace_handoff.fixtures import SPEC
from evals.workspace_handoff.run import MISSION, SESSION, create_mission, joined, parent, read_proofs, state
from evals.workspace_handoff_live.cloud_one_stage import configure_cloud
from evals.workspace_handoff_live.setup import Leader, prepared_task


ROUTES = [('glm-5.3-flash:cloud', ['file']),
          ('kimi-k2.7-code:cloud', ['terminal']),
          ('minimax-m3.1-flash:cloud', ['file', 'terminal'])]


def _with_secret(home, key, work):
    token = set_secret_scope({'OLLAMA_API_KEY': key}, profile_home=str(home))
    try:
        return work()
    finally:
        reset_secret_scope(token)


def run(output: Path, image: str, docker_host: str, credential_file: Path) -> dict:
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    from nara_state import SessionDB

    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    home = output / 'profile'
    home.mkdir()
    key = dotenv_values(credential_file).get('OLLAMA_API_KEY')
    if not isinstance(key, str) or not key:
        raise ValueError('Ollama Cloud credential unavailable')
    prior = {name: os.environ.get(name) for name in ('NARA_HOME', 'HOME', 'NARA_SINGLE_QUERY_SESSION')}
    os.environ.update(NARA_HOME=str(home), HOME=str(home), NARA_SINGLE_QUERY_SESSION='1')
    db = agent = None
    leader = Leader()
    try:
        with model_server(leader.reply, ['workspace-leader']) as (url, http):
            configure_cloud(home, url, image, docker_host, ROUTES, max_iterations=8)
            TemporalMemoryStore(home / 'memories/nara-temporal.db').add(
                json.dumps(SPEC), memory_id='csv-public-request', layer='semantic',
                source_type='fixture', source_ref='cloud-team-public-spec', status='active')
            db = SessionDB(db_path=home / 'state.db')
            db.ensure_session(SESSION, source='cli')
            create_mission(SESSION, MISSION)
            agent = parent(db, url)
            stages = []
            previous = None
            for index in range(3):
                task, identity = prepared_task(index, previous), f'cloud-stage-{index}'
                leader.begin(task, identity)
                conversation = _with_secret(home, key, lambda: agent.run_conversation(
                    'Execute the next CSV importer artifact stage.'))
                result = joined(conversation, identity)
                rows = result.get('results') or []
                delivery = rows[0].get('workspace_delivery') if len(rows) == 1 else None
                stages.append({'task': task, 'identity': identity, 'joined': result, 'delivery': delivery})
                if not delivery or delivery.get('status') != 'completed':
                    break
                previous = delivery
            before_replay = state()
            replay = None
            if len(stages) == 3 and stages[-1]['delivery']:
                last = stages[-1]
                replay = _with_secret(home, key, lambda: json.loads(agent._invoke_tool(
                    'delegate_task', {'tasks': [last['task']]}, 'cloud-team-replay',
                    tool_call_id=last['identity'])))
            replay_rows = (replay or {}).get('results') or []
            replay_verified = (len(replay_rows) == 1 and replay_rows[0].get('replayed') is True
                               and replay_rows[0].get('new_api_calls') == 0
                               and replay_rows[0].get('workspace_delivery') == stages[-1]['delivery']
                               and state() == before_replay)
            proofs = read_proofs()
            report = {'stages': stages, 'replay': replay, 'replay_verified': replay_verified,
                      'proofs': proofs, 'office_state': state(), 'leader_http_count': len(http),
                      'models_requested': [model for model, _ in ROUTES],
                      'server_models_attested': False, 'cost_status': 'unknown'}
            if key in json.dumps(report, default=str):
                raise RuntimeError('Credential appeared in the native result')
            (output / 'report.json').write_text(json.dumps(report, sort_keys=True, default=str))
            actual = [row['joined']['results'][0].get('model') for row in stages
                      if len(row['joined'].get('results') or []) == 1]
            outcome = {'completed_deliveries': sum(row['delivery'] is not None
                       and row['delivery']['status'] == 'completed' for row in stages),
                       'actual_models': actual, 'scores': [item['result']['score'] for item in proofs],
                       'replay_verified': replay_verified, 'leader_http_count': len(http),
                       'report_sha256': hashlib.sha256((output / 'report.json').read_bytes()).hexdigest()}
            outcome['passed'] = (outcome['completed_deliveries'] == 3
                                 and actual == [model for model, _ in ROUTES]
                                 and outcome['scores'] == [1.0, 1.0, 1.0] and replay_verified)
            return outcome
    finally:
        if agent is not None:
            agent.close()
        if db is not None:
            db.close()
        for name, value in prior.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--image', required=True)
    parser.add_argument('--docker-host', required=True)
    parser.add_argument('--credential-file', required=True, type=Path)
    args = parser.parse_args()
    outcome = run(args.output, args.image, args.docker_host, args.credential_file)
    print(json.dumps(outcome, sort_keys=True))
    return 0 if outcome['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
