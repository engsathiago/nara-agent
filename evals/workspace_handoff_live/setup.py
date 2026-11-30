"""Synthetic configuration and leader; children always use the observed local model routes."""

import json

from evals.workspace_handoff.fixtures import SPEC, SPECIALISTS, configure, task, tool_call, write


class Leader:
    def begin(self, prepared, identity):
        self.task, self.identity, self.issued = prepared, identity, False

    def reply(self, body):
        if body['model'] != 'workspace-leader':
            raise ValueError('Controlled endpoint cannot answer a child model')
        if self.issued:
            return {'role': 'assistant', 'content': 'Native delegation returned.'}
        self.issued = True
        return tool_call('delegate_task', {'tasks': [self.task]}, self.identity)


def configure_live(home, url, plan):
    import nara_yaml
    from nara_cli.config import atomic_config_write
    configure(home, url, plan['image'], plan['docker_host'])
    config = nara_yaml.safe_load((home / 'config.yaml').read_text())
    delegation = config['delegation']
    delegation['max_iterations'] = 8
    settings = delegation['backends']['nara-measured']
    settings['inventory'] = {'version': 1, 'timeout_seconds': 5}
    settings['routes'] = [{'provider': 'custom', 'model': row['model'], 'base_url': url, 'catalog': 'ollama',
        'capabilities': row['capabilities'], 'worker_profile': {'version': 1, 'toolsets': profile,
            'max_iterations': iterations}}
        for row, profile, iterations in zip(plan['models'], plan['profiles'], plan['iterations'])]
    settings['scoped_workspace']['budgets'] = plan['budgets']
    profiles = config['plugins']['entries']['mission_control']['settings']['specialist_worker_profiles']
    for name, profile, iterations in zip(SPECIALISTS, plan['profiles'], plan['iterations']):
        profiles['legiao:' + name] = {'version': 1, 'toolsets': profile, 'max_iterations': iterations}
    atomic_config_write(home / 'config.yaml', config)
    oracle = home / 'private-oracle.json'
    private = json.loads(oracle.read_text())
    private.update(cases=plan['private_cases'], private_marker=plan['private_marker'])
    write(oracle, private)
    from extensions.nara_temporal_memory.nara_temporal import TemporalMemoryStore
    TemporalMemoryStore(home / 'memories/nara-temporal.db').add(json.dumps(SPEC),
        memory_id='csv-public-request', layer='semantic', source_type='fixture',
        source_ref='workspace-live-public-spec', status='active')


def prepared_task(index, delivery):
    prepared = task(index, delivery)
    instructions = [
        'Read /opt/nara-worker/context.json. Its records[].content is a JSON STRING containing the public specification. '
        'Parse that string and write its exact JSON object as /opt/nara-worker/outbox/spec.json, preserving every key and value.',
        'Read /opt/nara-worker/inbox/spec.json. Implement the specified command using Python standard library only. '
        'Write /opt/nara-worker/outbox/converter.py. Require the exact ordered CSV header and exactly three fields per row. '
        'Parse quantity as integer and price as finite non-negative float; reject malformed input with exit 2 and no output file. '
        'Keep Unicode names, quoted/multiline fields, order and header-only input. Write output only after validating all rows.',
        'Read /opt/nara-worker/inbox/converter.py and review it against this public specification: ' + json.dumps(SPEC) + '. '
        'Correct defects if necessary. Execute a public test with CSV name,quantity,price\\nPublic,2,3.5\\n, '
        'expecting [{"name":"Public","quantity":2,"price":3.5}]. Write the reviewed converter.py into '
        '/opt/nara-worker/outbox and report.json with public_test_passed (actual boolean outcome) and source_sha256 '
        '(SHA256 of the exact delivered converter.py bytes). Do not claim a test passed if it did not execute.'
    ]
    prepared['context'] = instructions[index] + ' Deliver actual files, then give a brief final summary. No network or package installation.'
    return prepared
