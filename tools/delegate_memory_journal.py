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
            db.execute("INSERT OR IGNORE INTO operations VALUES (?,?,?)", (*self.key, signature))
            stored, = db.execute("SELECT signature FROM operations WHERE session=? AND call=?", self.key).fetchone()
            if stored != signature:
                raise ValueError("Scoped worker dispatch identity is already bound to another plan")

    @contextmanager
    def transaction(self):
        with closing(sqlite3.connect(self.path, timeout=5)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            yield db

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
