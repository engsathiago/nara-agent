"""Owner-verified mission and worker request ceilings for managed Kanban turns."""

from decimal import ROUND_FLOOR
import json
import time
import uuid
from pathlib import Path

from agent.request_cost_budget import RequestCostBudgetError, _amount, _contracts
from nara_state_runtime import RuntimeStoreError


def _leader_policy_budget(conn, logical_id, policy, mission_id, *, allow_terminal=False):
    """Resolve a chat leader from its bound mission and frozen launch policy."""
    from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
    from plugins.mission_control.store import MissionStore

    if not isinstance(mission_id, str) or not mission_id:
        raise RuntimeStoreError('budget_unavailable')
    database = conn.execute('PRAGMA database_list').fetchone()[2]
    path = Path(database).resolve().parent / 'plugin-data' / 'mission-control' / 'missions.db'
    if not path.is_file():
        raise RuntimeStoreError('budget_unavailable')
    mission = MissionStore(path).get(mission_id)
    if (mission is None or (not allow_terminal and mission.status in TERMINAL_MISSION_STATUSES)
            or mission.session_id != logical_id
            or mission.goal_ref.get('session_id') != logical_id
            or mission.budget.get('budget_usd') is None):
        raise RuntimeStoreError('budget_unavailable')
    try:
        config = json.loads(policy['config_json'])
        contracts = _contracts((config.get('mission_control') or {}).get('request_cost_contracts'))
        limit = _amount(mission.budget['budget_usd'], ROUND_FLOOR)
    except (KeyError, TypeError, ValueError, RequestCostBudgetError) as exc:
        raise RuntimeStoreError('budget_unavailable') from exc
    return mission_id, limit, limit, contracts


def _policy_budget(conn, session_id, mission_id=None, *, allow_terminal=False):
    from nara_state_local import POLICY_PREFIX
    from nara_state_local_lineage import local_physical_target

    session = conn.execute('SELECT chat_id FROM sessions WHERE id=?', (session_id,)).fetchone()
    if session is None or not session['chat_id']:
        raise RuntimeStoreError('budget_unavailable')
    logical_id = session['chat_id']
    row = conn.execute('SELECT value FROM state_meta WHERE key=?', (POLICY_PREFIX + logical_id,)).fetchone()
    if row is None or local_physical_target(conn, logical_id) != session_id:
        raise RuntimeStoreError('budget_unavailable')
    receipt = json.loads(row[0])
    policy = receipt['policy']
    if receipt['session_id'] != logical_id:
        raise RuntimeStoreError('budget_unavailable')
    if policy['source'] != 'kanban':
        if policy['source'] not in {'cli', 'tui', 'gui', 'acp', 'tool', 'oneshot'}:
            raise RuntimeStoreError('budget_unavailable')
        return _leader_policy_budget(conn, logical_id, policy, mission_id,
                                     allow_terminal=allow_terminal)
    context = json.loads(policy['kanban_json'])
    budget = context.get('request_cost_budget')
    if not isinstance(budget, dict) or set(budget) != {'mission_id', 'limit_usd', 'worker_limit_usd', 'contracts'}:
        raise RuntimeStoreError('budget_unavailable')
    try:
        mission_id = budget['mission_id']
        if not isinstance(mission_id, str) or not mission_id:
            raise RequestCostBudgetError('invalid mission id')
        return (mission_id, _amount(budget['limit_usd'], ROUND_FLOOR),
                _amount(budget['worker_limit_usd'], ROUND_FLOOR), _contracts(budget['contracts']))
    except (RequestCostBudgetError, KeyError, TypeError) as exc:
        raise RuntimeStoreError('budget_unavailable') from exc


def _open(db, conn, session_id, payload):
    mission_id, limit, worker_limit, contracts = _policy_budget(conn, session_id, payload.get('mission_id'))
    if (set(payload) != {'mission_id', 'limit_microusd', 'contracts'}
            or payload['mission_id'] != mission_id or payload['limit_microusd'] != limit
            or payload['contracts'] != contracts):
        raise RuntimeStoreError('budget_unavailable')
    encoded = json.dumps(contracts, sort_keys=True, separators=(',', ':'))
    conn.execute('INSERT OR IGNORE INTO mission_request_budgets '
                 '(mission_id,limit_microusd,contracts_json) VALUES(?,?,?)', (mission_id, limit, encoded))
    row = conn.execute('SELECT limit_microusd,contracts_json FROM mission_request_budgets WHERE mission_id=?',
                       (mission_id,)).fetchone()
    if tuple(row) != (limit, encoded):
        raise RuntimeStoreError('budget_unavailable')
    conn.execute('INSERT OR IGNORE INTO mission_request_workers '
                 '(worker_session_id,mission_id,limit_microusd) VALUES(?,?,?)',
                 (session_id, mission_id, worker_limit))
    worker = conn.execute('SELECT mission_id,limit_microusd FROM mission_request_workers '
                          'WHERE worker_session_id=? AND mission_id=?', (session_id, mission_id)).fetchone()
    if tuple(worker) != (mission_id, worker_limit):
        raise RuntimeStoreError('budget_unavailable')
    return {'mission_id': mission_id, 'worker_session_id': session_id}


def _fence_kanban_reservation(conn, session_id, mission_id):
    """Serialize the worker's paid request with revocation of its run grant.

    The owner already holds a SessionDB BEGIN IMMEDIATE. An attached Mission
    Store write lock is kept until that outer transaction commits, so a
    concurrent cancellation cannot pass between validation and reservation.
    """
    from nara_state_local import POLICY_PREFIX
    from nara_cli.kanban_dispatch_admission import require_current_claimed_run

    session = conn.execute('SELECT chat_id FROM sessions WHERE id=?', (session_id,)).fetchone()
    if session is None:
        raise RuntimeStoreError('budget_unavailable')
    row = conn.execute('SELECT value FROM state_meta WHERE key=?',
                       (POLICY_PREFIX + session['chat_id'],)).fetchone()
    if row is None:
        raise RuntimeStoreError('budget_unavailable')
    policy = json.loads(row[0])['policy']
    if policy['source'] != 'kanban':
        return
    context = json.loads(policy['kanban_json'])
    if context.get('request_cost_budget', {}).get('mission_id') != mission_id:
        raise RuntimeStoreError('budget_unavailable')

    databases = conn.execute('PRAGMA database_list').fetchall()
    main = next((Path(item[2]) for item in databases if item[1] == 'main'), None)
    if main is None:
        raise RuntimeStoreError('budget_unavailable')
    mission_path = (main.resolve().parent / 'plugin-data' / 'mission-control' / 'missions.db')
    if not mission_path.is_file():
        raise RuntimeStoreError('budget_unavailable')
    attached = next((Path(item[2]) for item in databases if item[1] == 'mission_budget_fence'), None)
    if attached is None:
        conn.execute('ATTACH DATABASE ? AS mission_budget_fence', (str(mission_path),))
    elif attached.resolve() != mission_path.resolve():
        raise RuntimeStoreError('budget_unavailable')
    # A no-op row update acquires the Mission Store's WAL write lock. The
    # projection is then checked through the plugin's normal validation hook.
    if conn.execute('UPDATE mission_budget_fence.missions SET mission_id=mission_id '
                    'WHERE mission_id=?', (mission_id,)).rowcount != 1:
        raise RuntimeStoreError('mission_admission')
    row = conn.execute('SELECT projection_json FROM mission_budget_fence.missions '
                       'WHERE mission_id=?', (mission_id,)).fetchone()
    if row is None:
        raise RuntimeStoreError('mission_admission')
    require_current_claimed_run(mission_snapshot=json.loads(row[0]),
        mission_id=mission_id, board=context['board'],
        task_id=context['task_id'], profile=context['profile'], run_id=context['run_id'],
        claim_lock=context['claim_lock'])


def _reserve(db, conn, session_id, payload):
    mission_id, _limit, _worker_limit, contracts = _policy_budget(conn, session_id, payload.get('mission_id'))
    if set(payload) != {'mission_id', 'contract_id', 'ceiling_microusd'} or payload['mission_id'] != mission_id:
        raise RuntimeStoreError('budget_unavailable')
    ceiling = payload['ceiling_microusd']
    if type(ceiling) is not int or not any(
        row['contract_id'] == payload['contract_id'] and row['ceiling_microusd'] == ceiling
        for row in contracts
    ):
        raise RuntimeStoreError('budget_unavailable')
    _fence_kanban_reservation(conn, session_id, mission_id)
    if conn.execute('UPDATE mission_request_budgets SET reserved_microusd=reserved_microusd+? '
                    'WHERE mission_id=? AND reserved_microusd<=limit_microusd-?',
                    (ceiling, mission_id, ceiling)).rowcount != 1:
        raise RuntimeStoreError('request_budget_exhausted')
    if conn.execute('UPDATE mission_request_workers SET reserved_microusd=reserved_microusd+? '
                    'WHERE worker_session_id=? AND mission_id=? AND reserved_microusd<=limit_microusd-?',
                    (ceiling, session_id, mission_id, ceiling)).rowcount != 1:
        raise RuntimeStoreError('request_budget_exhausted')
    request_id = uuid.uuid4().hex
    conn.execute('INSERT INTO mission_request_reservations '
                 '(request_id,mission_id,worker_session_id,contract_id,ceiling_microusd,admitted_at) '
                 'VALUES(?,?,?,?,?,?)',
                 (request_id, mission_id, session_id, payload['contract_id'], ceiling, time.time()))
    return {'request_id': request_id}


def _response(db, conn, session_id, payload):
    request = conn.execute('SELECT mission_id FROM mission_request_reservations '
                           'WHERE request_id=? AND worker_session_id=?',
                           (payload.get('request_id'), session_id)).fetchone()
    mission_id, *_ = _policy_budget(conn, session_id, request['mission_id'] if request else None,
                                   allow_terminal=True)
    if (set(payload) != {'request_id', 'status_code'} or not isinstance(payload['request_id'], str)
            or type(payload['status_code']) is not int or not 100 <= payload['status_code'] <= 599):
        raise RuntimeStoreError('invalid_params')
    row = conn.execute('SELECT response_status FROM mission_request_reservations '
                       'WHERE request_id=? AND mission_id=? AND worker_session_id=?',
                       (payload['request_id'], mission_id, session_id)).fetchone()
    if row is None or (row['response_status'] is not None and row['response_status'] != payload['status_code']):
        raise RuntimeStoreError('permission_denied')
    conn.execute('UPDATE mission_request_reservations SET response_status=? WHERE request_id=?',
                 (payload['status_code'], payload['request_id']))
    return {'value': None}


def _summary(db, conn, session_id, payload):
    mission_id, *_ = _policy_budget(conn, session_id, payload.get('mission_id'), allow_terminal=True)
    if set(payload) != {'mission_id'} or payload['mission_id'] != mission_id:
        raise RuntimeStoreError('budget_unavailable')
    mission = conn.execute('SELECT limit_microusd,reserved_microusd FROM mission_request_budgets '
                           'WHERE mission_id=?', (mission_id,)).fetchone()
    worker = conn.execute('SELECT limit_microusd,reserved_microusd FROM mission_request_workers '
                          'WHERE worker_session_id=? AND mission_id=?', (session_id, mission_id)).fetchone()
    if mission is None or worker is None:
        raise RuntimeStoreError('budget_unavailable')
    reservations = [dict(row) for row in conn.execute(
        'SELECT request_id,contract_id,ceiling_microusd,admitted_at,response_status '
        'FROM mission_request_reservations WHERE worker_session_id=? AND mission_id=? '
        'ORDER BY admitted_at,request_id', (session_id, mission_id)).fetchall()]
    return {'limit_microusd': worker['limit_microusd'], 'reserved_microusd': worker['reserved_microusd'],
            'worker_session_id': session_id,
            'mission_limit_microusd': mission['limit_microusd'],
            'mission_reserved_microusd': mission['reserved_microusd'], 'reservations': reservations}


MISSION_REQUEST_COST_HANDLERS = {
    'mission.request_cost.open': _open,
    'mission.request_cost.reserve': _reserve,
    'mission.request_cost.response': _response,
    'mission.request_cost.summary': _summary,
}
