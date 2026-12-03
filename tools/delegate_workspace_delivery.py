"""Native workspace lifecycle: durable inputs/seal, provider commit, and receipt-only recovery."""

from pathlib import Path
import logging
import sqlite3
import subprocess
import tempfile

from agent.execution_evidence import digest
from tools.delegate_workspace_contract import identifier, prepared_workspace, sha256

logger = logging.getLogger(__name__)


def _request(parent, plan, grant, journal, index):
    return {'version': 1, 'identity': {'parent_session_id': parent.session_id, 'tool_call_id': journal.key[1],
                                     'task_index': index, 'worker_id': grant.worker_id},
            'observation_context': plan['observation_context'],
            'execution': {key: value for key, value in plan['execution'].items() if key != 'port'},
            'plan_sha256': digest(plan)}


def _receipt(value, spool):
    required = {'version', 'delivery_id', 'manifest_artifact_id', 'manifest_sha256', 'identity',
                'status', 'files', 'input_delivery_ids'}
    if not isinstance(value, dict) or set(value) != required or type(value['version']) is not int or value['version'] != 1:
        raise ValueError('Invalid workspace delivery receipt')
    for key in ('delivery_id', 'manifest_artifact_id'):
        identifier(value[key])
    sha256(value['manifest_sha256'])
    request, manifest, prepared = spool['request'], spool['sealed'], spool['prepared']
    rows = value['files']
    expected = [{key: row[key] for key in ('path', 'sha256', 'size_bytes')} for row in manifest['files']]
    if not isinstance(rows, list) or len(rows) != len(expected):
        raise ValueError('Workspace receipt file count differs from its seal')
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'path', 'artifact_id', 'sha256', 'size_bytes'}:
            raise ValueError('Invalid workspace receipt file')
        identifier(row['artifact_id'])
    observed = [{key: row[key] for key in ('path', 'sha256', 'size_bytes')} for row in rows]
    inputs = sorted({row['delivery_id'] for row in prepared['input_manifest']['files']})
    if (observed != expected or value['identity'] != request['identity']
            or value['status'] != manifest['status'] or value['input_delivery_ids'] != inputs):
        raise ValueError('Workspace receipt differs from the sealed delivery')
    stored = {'version': 1, 'delivery_id': value['delivery_id'], 'identity': request['identity'],
              'plan_sha256': request['plan_sha256'], 'status': manifest['status'],
              'input_manifest': prepared['input_manifest'], 'input_manifest_sha256': manifest['input_manifest_sha256'],
              'output_contract': prepared['output_contract'], 'output_contract_sha256': manifest['output_contract_sha256'],
              'files': rows}
    if digest(stored) != value['manifest_sha256']:
        raise ValueError('Workspace receipt manifest digest differs from its provenance')
    return value


def _confirm_recovery_cleanup(spool, journal, index):
    from tools.delegate_scoped_terminal import _cleanup, _environment
    from tools.environments.docker import find_docker

    executable = find_docker()
    if not executable:
        raise RuntimeError('Workspace cleanup executable unavailable')
    with tempfile.TemporaryDirectory(prefix='nara-workspace-recovery-') as directory:
        env = _environment(Path(directory), spool['request']['execution']['terminal'], executable)
        _cleanup(executable, env, 'scoped-' + spool['request']['identity']['worker_id'])
    journal.confirm_workspace_cleanup(index)


def _commit(broker, parent, plan, journal, index, provider, config, *, replay):
    from tools.delegate_memory_journal import deliver_receipt
    spool = journal.workspace(index)
    if not spool or spool['sealed'] is None:
        return {'status': 'indeterminate', 'error': 'Workspace was admitted without a confirmed seal', 'new_api_calls': 0}
    result = spool['result']
    try:
        if broker.interrupted():
            raise ValueError('Workspace delivery interrupted')
        checked = deliver_receipt(broker, parent.session_id, plan['goal'], plan['execution']['memory_ids'], result)
        if checked.get('error'):
            raise ValueError('Workspace memory evidence is unavailable')
        current = provider.prepare_workspace(spool['request'], config)
        prepared_workspace(current, spool['request']['execution'])
        if current != spool['prepared']:
            raise ValueError('Workspace input authorization or content changed')
        if not spool['cleanup_confirmed']:
            if not replay:
                raise ValueError('Workspace cleanup not confirmed')
            _confirm_recovery_cleanup(spool, journal, index)
        if broker.interrupted():
            raise ValueError('Workspace delivery interrupted')
        receipt = _receipt(provider.commit_workspace_delivery({**spool['request'], 'manifest': spool['sealed']}, config), spool)
        delivered = {**result, 'status': receipt['status'], 'cleanup_status': 'confirmed', 'workspace_delivery': receipt}
        if replay:
            delivered.pop('_execution_evidence', None)
        journal.finish(index, {key: value for key, value in delivered.items() if key != '_execution_evidence'})
        return {**delivered, **({'replayed': True, 'new_api_calls': 0} if replay else {})}
    except Exception:
        # Provider boundaries may fail after committing. The sealed bundle remains
        # durable; a future call retries the idempotent commit, never the model.
        logger.warning('Workspace provider delivery or receipt validation failed', exc_info=True)
        return {'status': 'indeterminate', 'worker_id': spool['request']['identity']['worker_id'],
                'api_calls': result.get('api_calls'), 'new_api_calls': 0 if replay else result.get('api_calls'),
                'delivery_status': 'pending', 'error': 'Sealed workspace delivery is not confirmed',
                **({'replayed': True} if replay else {}),
                **({'_execution_evidence': result['_execution_evidence']} if not replay and '_execution_evidence' in result else {})}


def run_workspace_plan(broker, parent, plan, grant, journal, index, provider, config, *, model_connection=None):
    from tools.delegate_scoped_terminal import run_terminal_worker

    request = _request(parent, plan, grant, journal, index)
    prepared = prepared_workspace(provider.prepare_workspace(request, config), request['execution'])
    journal.stage_workspace(index, request, prepared)
    spec = plan['execution']
    result = run_terminal_worker(broker, grant, plan['model'], plan['steps'], spec['terminal'], spec.get('port'),
                                 instructions=plan['instructions'], workspace=prepared, budgets=spec['budgets'],
                                 toolsets=plan['worker_profile']['toolsets'],
                                 seal=lambda manifest, observed: journal.seal_workspace(index, manifest, observed),
                                 **({'model_connection': model_connection} if model_connection is not None else {}))
    if journal.workspace(index)['sealed'] is None:
        return result
    if result.get('cleanup_status') == 'confirmed':
        journal.confirm_workspace_cleanup(index)
    return _commit(broker, parent, plan, journal, index, provider, config, replay=False)


def replay_workspace(broker, parent, plan, journal, index, provider, config, receipt):
    """Corrupt durable evidence cannot obscure the fact that this replay ran no worker."""
    from tools.delegate_memory_journal import deliver_receipt
    try:
        if journal.workspace(index) is None:
            return deliver_receipt(broker, parent.session_id, plan['goal'], plan['execution']['memory_ids'], receipt)
        return recover_workspace(broker, parent, plan, journal, index, provider, config)
    except (OSError, ValueError, KeyError, TypeError, sqlite3.Error):
        return {'status': 'indeterminate', 'api_calls': None, 'new_api_calls': 0, 'replayed': True,
                'error': 'Stored workspace evidence is unavailable'}


def recover_workspace(broker, parent, plan, journal, index, provider, config):
    from tools.delegate_workspace_events import WorkspaceEvents
    spool = journal.workspace(index)
    if spool and spool['sealed'] is None:
        try:
            _confirm_recovery_cleanup(spool, journal, index)
            cleanup = 'confirmed'
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            cleanup = 'unknown'
        result = {'status': 'indeterminate', 'error': 'Workspace was admitted without a confirmed seal',
                  'replayed': True, 'new_api_calls': 0, 'cleanup_status': cleanup}
    else:
        result = _commit(broker, parent, plan, journal, index, provider, config, replay=True)
    if result.get('workspace_delivery') or (spool and spool['sealed'] is None):
        evidence = (spool.get('result') or {}).get('_execution_evidence')
        try:
            return WorkspaceEvents(journal, index).reconcile(result, evidence)
        except (OSError, ValueError, RuntimeError):
            return {**result, 'status': 'indeterminate', 'delivery_status': 'pending_observation',
                    'feedback_status': 'unconfirmed', 'new_api_calls': 0, 'replayed': True}
    return result
