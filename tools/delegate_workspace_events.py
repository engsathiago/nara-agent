"""Durable lifecycle outbox for native workspace recovery, using the existing observer hook."""

import json

from agent.execution_evidence import digest


class WorkspaceEvents:
    def __init__(self, journal, index):
        self.journal, self.index = journal, index
        with journal.transaction() as db:
            db.execute('CREATE TABLE IF NOT EXISTS workspace_observations '
                       '(session TEXT, call TEXT, ordinal INTEGER, phase TEXT, body TEXT, digest TEXT, delivered INTEGER, '
                       'PRIMARY KEY(session,call,ordinal,phase))')

    def stored(self, phase):
        with self.journal.transaction() as db:
            row = db.execute('SELECT body,digest,delivered FROM workspace_observations '
                             'WHERE session=? AND call=? AND ordinal=? AND phase=?',
                             (*self.journal.key, self.index, phase)).fetchone()
        if row is None:
            return None
        if len(row[0].encode()) > 262144:
            raise ValueError('Workspace observation exceeds its bound')
        value = json.loads(row[0])
        if digest(value) != row[1]:
            raise ValueError('Workspace observation failed its integrity check')
        return value, bool(row[2])

    def prepare(self, phase, execution, metadata):
        if phase not in ('start', 'stop'):
            return execution
        value = {'execution': execution, 'metadata': metadata}
        body = json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)
        if len(body.encode()) > 262144:
            raise ValueError('Workspace observation exceeds its bound')
        with self.journal.transaction() as db:
            db.execute('INSERT OR IGNORE INTO workspace_observations VALUES (?,?,?,?,?,?,0)',
                       (*self.journal.key, self.index, phase, body, digest(value)))
        saved, _ = self.stored(phase)
        if saved != value:
            raise ValueError('Workspace lifecycle observation changed after admission')
        return saved['execution']

    def acknowledge(self, phase, responses=None):
        if phase == 'stop':
            saved = self.stored(phase)
            expected = {'version': 1, 'execution_sha256': digest(saved[0]['execution'])}
            if not any(isinstance(row, dict) and row.get('workspace_observation_ack') == expected for row in (responses or [])):
                raise ValueError('Workspace stop has no matching canonical consumer acknowledgement')
        if phase in ('start', 'stop'):
            with self.journal.transaction() as db:
                db.execute('UPDATE workspace_observations SET delivered=1 '
                           'WHERE session=? AND call=? AND ordinal=? AND phase=?',
                           (*self.journal.key, self.index, phase))

    def _missing_stop(self, result, evidence):
        from tools.delegate_execution_payload import payload
        row = self.stored('start')
        if row is None:
            raise ValueError('Workspace completion has no durable observed start')
        start, metadata = row[0]['execution'], row[0]['metadata']
        observation = {key: start.get(key) for key in ('input', 'runtime', 'observation_context',
                       'execution_environment', 'execution_capabilities', 'execution_pair')}
        observation.update(tool_call_id=start['identity']['tool_call_id'], task_index=start['identity']['task_index'],
                           planned=start['route']['planned'])
        execution = payload(metadata, observation, evidence=evidence, result=result,
                            status=result['status'], elapsed=None, stopped=True)
        self.prepare('stop', execution, metadata)
        return self.stored('stop')

    def reconcile(self, result, evidence):
        from nara_cli.lifecycle import has_hook, invoke_hook
        from tools.delegate_tool_routes import delegated_profile_scope

        saved, delivered = self.stored('stop') or self._missing_stop(result, evidence)
        execution, metadata = saved['execution'], saved['metadata']
        if not delivered:
            responses = []
            with delegated_profile_scope(self.journal.path.parents[2]):
                if has_hook('subagent_execution'):
                    responses = invoke_hook('subagent_execution', phase='stop', status=execution['outcome']['status'],
                                            execution=execution, **metadata)
            self.acknowledge('stop', responses)
        original_status = execution['outcome']['status']
        if original_status != result['status']:
            return {**result, 'status': 'indeterminate', 'feedback_status': original_status,
                    'delivery_status': 'committed' if result.get('workspace_delivery') else 'unconfirmed'}
        return {**result, 'feedback_status': original_status}
