"""Construct the exact local worker agents in fresh profiles, without entering a turn."""

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

from evals.workspace_handoff.fixtures import write
from evals.workspace_handoff_live.plan import UPSTREAM, source_identity


def constructor(plan, index):
    with tempfile.TemporaryDirectory(prefix='nara-csv-constructor-') as temporary:
        home = Path(temporary)
        os.environ.update(HOME=str(home), NARA_HOME=str(home / 'profile'), DOCKER_HOST=plan['docker_host'])
        from tools.delegate_scoped_terminal_worker import _configure
        _configure({'image': plan['image'], 'workspace': {}})
        from run_agent import AIAgent
        agent = AIAgent(model=plan['models'][index]['model'], provider='custom', base_url=UPSTREAM + '/v1',
            api_key='local-worker', enabled_toolsets=plan['profiles'][index], quiet_mode=True, platform='subagent',
            side_agent=True, session_id='constructor-preflight', prefill_messages=None, load_soul_identity=False,
            skip_context_files=True, skip_memory=True, skip_background_review=True, max_iterations=plan['iterations'][index],
            max_tokens=plan['budgets']['max_output_tokens'], run_budget_seconds=plan['budgets']['run_seconds'],
            fallback_model=[], reasoning_config={'enabled': False})
        try:
            return {'model': agent.model, 'context_length': agent.context_compressor.context_length,
                    'constructor_returned': True, 'turns_started': 0}
        finally:
            agent.close()


def preflight(output):
    plan = json.loads((output / 'plan.json').read_text())
    source = source_identity()
    if source != plan['source']:
        raise ValueError('Native preflight requires the declared source')
    environment = {key: os.environ[key] for key in ('PATH', 'LANG', 'TZ', 'TMPDIR') if key in os.environ}
    environment['PYTHONPATH'] = str(Path(__file__).resolve().parents[2])
    rows = []
    for index, model in enumerate(plan['models']):
        result = subprocess.run([sys.executable, '-m', 'evals.workspace_handoff_live.preflight', '--output', str(output),
            '--constructor', str(index)], env=environment, capture_output=True, text=True, timeout=45, check=False)
        rows.append({'model': model['model'], 'exit_code': result.returncode, 'stdout': result.stdout[:65536],
                     'stderr': result.stderr[:65536]})
        if result.returncode:
            break
    report = {'source': source, 'rows': rows, 'passed': len(rows) == 3 and all(row['exit_code'] == 0 for row in rows),
              'turns_started': 0, 'model_loading_verified': False}
    write(output / 'preflight.json', report)
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--constructor', type=int, choices=range(3))
    args = parser.parse_args()
    if args.constructor is not None:
        print(json.dumps(constructor(json.loads((args.output / 'plan.json').read_text()), args.constructor)))
    else:
        result = preflight(args.output.resolve())
        print(json.dumps(result, indent=2))
        raise SystemExit(0 if result['passed'] else 1)
