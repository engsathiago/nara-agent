"""Durable admission keyed by the authenticated dispatch envelope, never model arguments."""

import hashlib
import json
import os
import sqlite3
from contextlib import closing, contextmanager


class WorkerJournal:
    def __init__(self, home, session_id, call_id, plans, model, steps, execution=None):
        if not isinstance(call_id, str) or not 0 < len(call_id) <= 1024:
            raise ValueError("Invalid scoped worker dispatch identity")
        root = home / "state" / "scoped-workers"
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = root / "operations.db"
        os.close(os.open(self.path, os.O_CREAT | os.O_RDWR, 0o600))
        self.key = (session_id, call_id)
        payload = [1, plans, model, steps] if execution is None else [2, plans, model, steps, execution]
        body = json.dumps(payload, separators=(",", ":"), sort_keys=True)
        signature = hashlib.sha256(body.encode()).hexdigest()
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS operations (session TEXT, call TEXT, signature TEXT NOT NULL,"
                       " PRIMARY KEY(session,call))")
            db.execute("CREATE TABLE IF NOT EXISTS workers (session TEXT, call TEXT, ordinal INTEGER,"
                       " receipt TEXT, PRIMARY KEY(session,call,ordinal))")
            db.execute("CREATE TABLE IF NOT EXISTS workspace_spools (session TEXT, call TEXT, ordinal INTEGER,"
                       " body TEXT NOT NULL, PRIMARY KEY(session,call,ordinal))")
            db.execute("INSERT OR IGNORE INTO operations VALUES (?,?,?)", (*self.key, signature))
            stored, = db.execute("SELECT signature FROM operations WHERE session=? AND call=?", self.key).fetchone()
            if stored != signature:
                raise ValueError("Scoped worker dispatch identity is already bound to another plan")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

    def workspace_lock(self, index):
        """Kernel-held exclusion only; admissions and authority remain in the journal."""
        from tools.browser_launcher_holders import records_lock
        identity = hashlib.sha256(json.dumps([*self.key, index]).encode()).hexdigest()
        directory = self.path.parent / 'workspace-locks' / identity
        directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        return records_lock(directory, blocking=False)

    def existing(self, index, *, claim=False):
        with self.transaction() as db:
            key = (*self.key, index)
            row = db.execute("SELECT receipt FROM workers WHERE session=? AND call=? AND ordinal=?", key).fetchone()
            if row is None:
                if claim:
                    db.execute("INSERT INTO workers VALUES (?,?,?,NULL)", key)
                return None
            if row[0] is None:
                return {"status": "indeterminate", "error": "Worker already admitted; completion unconfirmed",
                        "new_api_calls": 0}
            return {**json.loads(row[0]), "replayed": True, "new_api_calls": 0}

    def finish(self, index, result):
        with self.transaction() as db:
            db.execute("UPDATE workers SET receipt=? WHERE session=? AND call=? AND ordinal=? AND receipt IS NULL",
                       (json.dumps(result), *self.key, index))

    def workspace(self, index):
        """Native durable spool: never a plugin-supplied filesystem path."""
        from agent.execution_evidence import digest
        with self.transaction() as db:
            row = db.execute('SELECT body FROM workspace_spools WHERE session=? AND call=? AND ordinal=?',
                             (*self.key, index)).fetchone()
        if row is None:
            return None
        if len(row[0].encode()) > 5 * 1048576:
            raise ValueError('Stored workspace exceeds its journal bound')
        spool = json.loads(row[0])
        if digest({'request': spool['request'], 'prepared': spool['prepared']}) != spool['prepared_sha256']:
            raise ValueError('Stored workspace preparation failed its integrity check')
        if spool['sealed'] is not None and digest({'manifest': spool['sealed'], 'result': spool['result']}) != spool['seal_sha256']:
            raise ValueError('Stored workspace seal failed its integrity check')
        return spool

    def stage_workspace(self, index, request, prepared):
        from agent.execution_evidence import digest
        body = json.dumps({'request': request, 'prepared': prepared, 'sealed': None,
                           'result': None, 'cleanup_confirmed': False, 'seal_sha256': None,
                           'prepared_sha256': digest({'request': request, 'prepared': prepared})}, sort_keys=True, allow_nan=False)
        if len(body.encode()) > 4 * 1048576:
            raise ValueError('Workspace preparation exceeds journal bound')
        with self.transaction() as db:
            db.execute('INSERT INTO workspace_spools VALUES (?,?,?,?)', (*self.key, index, body))

    def seal_workspace(self, index, manifest, result):
        """Persist bytes and execution metadata together before the worker may clean up."""
        from agent.execution_evidence import digest
        with self.transaction() as db:
            key = (*self.key, index)
            row = db.execute('SELECT body FROM workspace_spools WHERE session=? AND call=? AND ordinal=?', key).fetchone()
            if row is None:
                raise ValueError('Workspace was not prepared')
            spool = json.loads(row[0])
            if spool['sealed'] is not None:
                raise ValueError('Workspace outbox was already sealed')
            spool.update(sealed=manifest, result=result, seal_sha256=digest({'manifest': manifest, 'result': result}))
            body = json.dumps(spool, sort_keys=True, allow_nan=False)
            if len(body.encode()) > 5 * 1048576:
                raise ValueError('Workspace delivery exceeds journal bound')
            db.execute('UPDATE workspace_spools SET body=? WHERE session=? AND call=? AND ordinal=?', (body, *key))

    def confirm_workspace_cleanup(self, index):
        with self.transaction() as db:
            key = (*self.key, index)
            row = db.execute('SELECT body FROM workspace_spools WHERE session=? AND call=? AND ordinal=?', key).fetchone()
            if row:
                spool = json.loads(row[0])
                spool['cleanup_confirmed'] = True
                db.execute('UPDATE workspace_spools SET body=? WHERE session=? AND call=? AND ordinal=?',
                           (json.dumps(spool, sort_keys=True, allow_nan=False), *key))


def deliver_receipt(broker, session_id, goal, ids, receipt):
    """A durable summary may quote memory. Reauthorize its evidence before returning it."""
    grant = broker.issue(session_id, goal, ids)
    try:
        broker.require_active(grant)
        for key, digest in receipt.get("read_evidence", {}).items():
            item = broker.read(grant, key)
            if "content" not in item or hashlib.sha256(item["content"].encode()).hexdigest() != digest:
                return {"status": "error", "error": "Stored worker evidence is no longer current", "new_api_calls": 0}
        return receipt
    finally:
        broker.revoke(grant)
