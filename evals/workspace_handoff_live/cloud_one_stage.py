"""One real cloud workspace task through native delegation and Mission Control."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path

from dotenv import dotenv_values

from agent.secret_scope import reset_secret_scope, set_secret_scope
from evals.automatic_exploration.http_fixture import model_server
from evals.workspace_handoff.fixtures import SPEC, configure
from evals.workspace_handoff.run import MISSION, SESSION, create_mission, joined, parent, read_proofs, state
from evals.workspace_handoff_live.setup import Leader, prepared_task


MODEL = 'glm-5.3-flash:cloud'


def configure_cloud(home: Path, url: str, image: str, docker_host: str,
                    routes: list[tuple[str, list[str]]], max_iterations: int = 5) -> None:
    import nara_yaml

    configure(home, url, image, docker_host)
    config = nara_yaml.safe_load((home / 'config.yaml').read_text())
    settings = config['delegation']['backends']['nara-measured']
    settings['routes'] = [{'provider': 'ollama-cloud', 'model': model,
        'base_url': 'https://ollama.com/v1',
        'worker_profile': {'version': 1, 'toolsets': profile, 'max_iterations': max_iterations},
        'capabilities': {'supports_tools': True, 'supports_reasoning': False,
                         'supports_vision': False, 'context_window': 131072}}
        for model, profile in routes]
    settings['scoped_workspace']['budgets'] = {'max_output_tokens': 2048, 'run_seconds': 100}
    (home / 'config.yaml').write_text(nara_yaml.safe_dump(config))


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
    leader = Leader()
    db = agent = None
    try:
        with model_server(leader.reply, ['workspace-leader']) as (url, http):
            configure_cloud(home, url, image, docker_host, [(MODEL, ['file'])])
            TemporalMemoryStore(home / 'memories/nara-temporal.db').add(
                json.dumps(SPEC), memory_id='csv-public-request', layer='semantic',
                source_type='fixture', source_ref='cloud-workspace-public-spec', status='active')
            db = SessionDB(db_path=home / 'state.db')
            db.ensure_session(SESSION, source='cli')
            create_mission(SESSION, MISSION)
            agent = parent(db, url)
            task = prepared_task(0, None)
            leader.begin(task, 'cloud-stage-0')
            token = set_secret_scope({'OLLAMA_API_KEY': key}, profile_home=str(home))
            try:
                conversation = agent.run_conversation('Execute the next CSV importer artifact stage.')
            finally:
                reset_secret_scope(token)
            result = joined(conversation, 'cloud-stage-0')
            rows = result.get('results') or []
            delivery = rows[0].get('workspace_delivery') if len(rows) == 1 else None
            before_replay = state()
            token = set_secret_scope({'OLLAMA_API_KEY': key}, profile_home=str(home))
            try:
                replay = json.loads(agent._invoke_tool('delegate_task', {'tasks': [task]},
                                                       'cloud-replay', tool_call_id='cloud-stage-0'))
            finally:
                reset_secret_scope(token)
            replay_rows = replay.get('results') or []
            replay_verified = (len(replay_rows) == 1 and replay_rows[0].get('replayed') is True
                               and replay_rows[0].get('new_api_calls') == 0
                               and replay_rows[0].get('workspace_delivery') == delivery
                               and state() == before_replay)
            report = {'joined': result, 'delivery': delivery, 'office_state': state(),
                      'proofs': read_proofs(), 'leader_http_count': len(http),
                      'replay': replay, 'replay_verified': replay_verified,
                      'model_requested': MODEL, 'server_model_attested': False,
                      'cost_status': 'unknown'}
            if key in json.dumps(report, default=str):
                raise RuntimeError('Credential appeared in the native result')
            (output / 'report.json').write_text(json.dumps(report, sort_keys=True, default=str))
            return {'status': rows[0].get('status') if rows else 'missing',
                    'delivery_status': delivery.get('status') if delivery else None,
                    'api_calls': rows[0].get('api_calls') if rows else None,
                    'files': [item['path'] for item in delivery.get('files', [])] if delivery else [],
                    'scores': [proof['result']['score'] for proof in report['proofs']],
                    'replay_verified': replay_verified,
                    'leader_http_count': len(http),
                    'report_sha256': hashlib.sha256((output / 'report.json').read_bytes()).hexdigest()}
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
    result = run(args.output, args.image, args.docker_host, args.credential_file)
    print(json.dumps(result, sort_keys=True))
    return 0 if (result['status'] == result['delivery_status'] == 'completed'
                 and result['scores'] == [1.0] and result['replay_verified']) else 1


if __name__ == '__main__':
    raise SystemExit(main())
