"""Compare scoped workers on one durable memory snapshot without another executor."""

import copy
import hashlib
import json
import re
import sqlite3
from contextlib import closing


MAX_SNAPSHOT_BYTES = 2 ** 21


def _encode(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)


def _digest(value):
    return hashlib.sha256(_encode(value).encode()).hexdigest()


def validate_pair(value):
    if value is None:
        return None
    fields = {"version", "id", "role", "source_task_index", "original_context_sha256"}
    if (not isinstance(value, dict) or set(value) != fields or type(value["version"]) is not int
            or value["version"] != 1 or not isinstance(value["id"], str)
            or not 1 <= len(value["id"]) <= 128 or value["role"] not in ("control", "challenger")
            or type(value["source_task_index"]) is not int or value["source_task_index"] < 0
            or not isinstance(value["original_context_sha256"], str)
            or not re.fullmatch(r"[0-9a-f]{64}", value["original_context_sha256"])):
        raise ValueError("Invalid backend execution_pair contract")
    return copy.deepcopy(value)


def _budget(plan):
    return {"worker_profile": plan["worker_profile"], "max_iterations": plan["steps"],
            "terminal": plan["execution"]["terminal"],
            **({key: plan['execution'][key] for key in ('workspace', 'budgets')} if plan['execution'].get('version') == 2 else {})}


def validate_pairs(plans):
    groups, challengers = {}, []
    for index, plan in enumerate(plans):
        pair = plan.get("execution_pair")
        if pair is not None:
            validate_pair(pair)
            groups.setdefault(pair["id"], []).append(index)
            if pair["role"] == "challenger":
                challengers.append(index)
    if challengers and challengers != list(range(len(plans) - len(challengers), len(plans))):
        raise ValueError("Execution challengers must follow every original task")
    for indices in groups.values():
        if len(indices) != 2:
            raise ValueError("Execution pair requires exactly one control and one challenger")
        first, second = (plans[index] for index in indices)
        left, right = first["execution_pair"], second["execution_pair"]
        if (left["role"] != "control" or right["role"] != "challenger"
                or left["source_task_index"] != indices[0] or right["source_task_index"] != indices[0]
                or left["original_context_sha256"] != right["original_context_sha256"]
                or first["goal"] != second["goal"]
                or first["execution"]["memory_ids"] != second["execution"]["memory_ids"]
                or _budget(first) != _budget(second)):
            raise ValueError("Execution pair must share original input, memory IDs, tools and budget")
    return groups


def _capture(broker, ids):
    """Read all selected rows in one SQLite snapshot; unavailable is not silently omitted."""
    if broker.interrupted():
        raise ValueError("Execution pair was interrupted before snapshot")
    if not ids:
        return {}
    with closing(sqlite3.connect(broker.database, uri=True)) as db:
        db.execute("BEGIN")
        records = {}
        for key in ids:
            row = db.execute("SELECT content FROM memories WHERE memory_id=? AND status='active' AND valid_to IS NULL", (key,)).fetchone()
            if row is None:
                raise ValueError("Execution pair memory is unavailable")
            records[key] = row[0][:16000]
    if len(_encode(records).encode()) > MAX_SNAPSHOT_BYTES:
        raise ValueError("Execution pair memory snapshot exceeds its bound")
    return records


def _frozen_snapshot(journal, pair_id, broker, ids):
    with journal.transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS pair_snapshots (session TEXT, call TEXT, pair TEXT, "
                   "body TEXT NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(session,call,pair))")
        key = (*journal.key, pair_id)
        row = db.execute("SELECT body,digest FROM pair_snapshots WHERE session=? AND call=? AND pair=?", key).fetchone()
        if row is None:
            records = _capture(broker, ids)
            body, digest = _encode(records), _digest(records)
            db.execute("INSERT INTO pair_snapshots VALUES (?,?,?,?,?)", (*key, body, digest))
        else:
            if len(row[0].encode()) > MAX_SNAPSHOT_BYTES:
                raise ValueError("Stored execution pair snapshot exceeds its bound")
            records, digest = json.loads(row[0]), row[1]
            if _digest(records) != digest or set(records) != set(ids):
                raise ValueError("Stored execution pair snapshot integrity mismatch")
    # A stored snapshot never substitutes for current authorization. Compare current
    # rows without replacing the durable content or admitting an uncertain worker.
    if row is not None and _capture(broker, ids) != records:
        raise ValueError("Execution pair memory changed after its frozen snapshot")
    return records, digest


def prepare_snapshots(plans, journal, home, parent):
    from tools.delegate_memory_reader import MemoryBroker
    groups = validate_pairs(plans)
    prepared, snapshots = copy.deepcopy(plans), {}
    broker = MemoryBroker(home, lambda: parent.is_interrupted is True)
    for pair_id, indices in groups.items():
        plan = plans[indices[0]]
        records, digest = _frozen_snapshot(journal, pair_id, broker, plan["execution"]["memory_ids"])
        for index in indices:
            snapshots[index] = copy.deepcopy(records)
            prepared[index]["execution_pair"].update(snapshot_sha256=digest, execution_budget_sha256=_digest(_budget(plan)))
    return prepared, snapshots


def task_admission_error(tasks, routes, maximum):
    from tools.delegate_tool_tasks import _validate_batch_tasks
    trusted = all(route.scoped_execution is not None and not route.error for route in routes)
    originals = [task for task, route in zip(tasks, routes) if not (
        trusted and route.execution_pair and route.execution_pair['role'] == 'challenger')]
    if len(originals) > maximum:
        return (f"Too many tasks: {len(originals)} provided, but max_concurrent_children is {maximum}. "
                "Reduce the original task count or split the delegate_task call.")
    # Full pair validation still precedes scoped admission; model metadata cannot
    # authorize expansion. Preserve the legacy single-goal placeholder exemption.
    return _validate_batch_tasks(originals) if len(originals) >= 2 else None


def _skip(journal, index, reason):
    if journal.existing(index, claim=True) is None:
        journal.finish(index, {"status": "skipped", "api_calls": 0, "new_api_calls": 0,
                               "reason": reason, "error": "Additional paired worker was not started"})


def _verify_cloud_model(model):
    """Check the exact Ollama Cloud catalog before admitting a durable worker."""
    import urllib.request
    from agent.secret_scope import get_secret_str

    key = get_secret_str('OLLAMA_API_KEY', '').strip()
    if not key:
        raise ValueError('Scoped cloud workspace credential unavailable')
    request = urllib.request.Request('https://ollama.com/v1/models',
                                     headers={'Authorization': 'Bearer ' + key})
    with urllib.request.urlopen(request, timeout=8) as response:
        catalog = json.load(response)
    rows = catalog.get('data') if isinstance(catalog, dict) else None
    if not isinstance(rows, list) or model.removesuffix(':cloud') not in {
            row.get('id') for row in rows if isinstance(row, dict) and isinstance(row.get('id'), str)}:
        raise ValueError('Scoped cloud workspace model unavailable in provider catalog')


def _model_identity(plan):
    execution = plan['execution']
    return plan['model'], execution['backend'], execution.get('port')


def _verify_plan_model(plan):
    from tools.delegate_memory_reader import _verify_model

    model, backend, port = _model_identity(plan)
    if backend == 'ollama-cloud-workspace':
        _verify_cloud_model(model)
    else:
        _verify_model(model, port=port)


def admit_pending(parent, plans, journal, skip_indices=()):
    import http.client
    from tools.delegate_tool import _oneshot_spawn_budget

    pending = [index for index in range(len(plans)) if index not in skip_indices and journal.existing(index) is None]
    challengers = [index for index in pending if plans[index].get('execution_pair', {}).get('role') == 'challenger']
    originals = [index for index in pending if index not in challengers]
    checked = set()
    for index in originals:
        plan = plans[index]
        identity = _model_identity(plan)
        if identity not in checked:
            _verify_plan_model(plan)
            checked.add(identity)
    if originals and (refusal := _oneshot_spawn_budget(parent, len(originals))):
        return refusal
    for index in challengers:
        plan = plans[index]
        identity = _model_identity(plan)
        try:
            if identity not in checked:
                _verify_plan_model(plan)
                checked.add(identity)
        except (ValueError, OSError, http.client.HTTPException):
            _skip(journal, index, 'challenger_model_unavailable')
            continue
        if _oneshot_spawn_budget(parent, 1):
            _skip(journal, index, 'challenger_session_budget_unavailable')
    return None
