"""A capped chat mission reaches a real Kanban worker without exceeding its HTTP ceiling."""

from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
import json
import os
import signal
from threading import Event

import pytest

from nara_cli import kanban_db
from nara_cli.kanban_db_connect import connect
from plugins.mission_control.contracts import Mission
from plugins.mission_control.store import MissionStore
from plugins.mission_control.request_budget import goal_judge_contract
from plugins.mission_control.mission_surface import start_mission_tool
from agent.request_cost_budget import _amount, _contracts
from decimal import ROUND_FLOOR
from tests.e2e.core.kanban._helpers import Board, wait_until
from tests.fakes.fake_llm_provider import FakeLLMServer, Hang, Text, ToolCall


def test_goal_judge_needs_an_explicit_covered_route():
    rows = _contracts([{"contract_id": "primary", "provider": "custom",
                        "base_url": "http://127.0.0.1:11434/v1", "model": "primary",
                        "max_request_cost_usd": .01},
                       {"contract_id": "judge", "provider": "custom",
                        "base_url": "http://127.0.0.1:11434/v1", "model": "judge",
                        "max_request_cost_usd": .01}])
    cap = _amount(.02, ROUND_FLOOR)
    assert goal_judge_contract({"auxiliary": {"goal_judge": {
        "provider": "custom", "model": "judge", "base_url": "http://127.0.0.1:11434/v1"}}}, rows, cap, cap)
    assert not goal_judge_contract({"auxiliary": {"goal_judge": {
        "provider": "auto", "model": "judge", "base_url": "http://127.0.0.1:11434/v1"}}}, rows, cap, cap)
    assert not goal_judge_contract({"auxiliary": {"goal_judge": {
        "provider": "custom", "model": "missing", "base_url": "http://127.0.0.1:11434/v1"}}}, rows, cap, cap)


@pytest.mark.live_system_guard_bypass
def test_chat_started_budget_reaches_a_real_kanban_worker(tmp_path, monkeypatch):
    with FakeLLMServer(aux=lambda _: Text('Card completed')) as server:
        extra = ('kanban:\n  dispatch_in_gateway: false\n'
                 'mission_control:\n  max_worker_cost_usd: 0.01\n'
                 '  request_cost_contracts:\n'
                 '    - contract_id: primary\n      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: fake-model\n      max_request_cost_usd: 0.01\n')
        board = Board(tmp_path, server.base_url, extra_config=extra)
        monkeypatch.setenv('NARA_HOME', str(board.nara_home))
        monkeypatch.setenv('NARA_KANBAN_HOME', str(board.nara_home))
        started = start_mission_tool('Complete card', ['card done'], budget_usd=.01,
                                     session_id='chat-budget', tool_call_id='start-1')
        assert started['status'] == 'running' and started['budget_usd'] == .01
        mission_id = started['mission_id']
        store = MissionStore.open_default()
        key = f'mission:{mission_id}:task:card'
        with closing(connect()) as conn:
            task_id = kanban_db.create_task(conn, title='Complete card', assignee='default',
                workspace_kind='dir', workspace_path=str(tmp_path), idempotency_key=key)
        store.request_task(mission_id, 'card', {'board': 'default', 'idempotency_key': key})
        store.link_task(mission_id, 'card', task_id, 'ready')
        try:
            assert [row['task_id'] for row in board.dispatch()['spawned']] == [task_id]
            wait_until(lambda: len(server.requests) == 1, 30, 'chat-budgeted worker request')
            from nara_state import SessionDB
            db = SessionDB(db_path=board.nara_home / 'state.db')
            try:
                with db._read_ctx() as conn:
                    row = conn.execute('SELECT limit_microusd,reserved_microusd '
                                       'FROM mission_request_budgets WHERE mission_id=?',
                                       (mission_id,)).fetchone()
                assert tuple(row) == (10000, 10000)
            finally:
                db.close()
        finally:
            board.kill_workers()


@pytest.mark.live_system_guard_bypass
def test_cancelled_run_cannot_reserve_another_model_request(tmp_path, monkeypatch):
    from nara_state import SessionDB
    from nara_state_mission_request_costs import _reserve
    from nara_state_runtime import RuntimeStoreError
    from nara_cli import kanban_dispatch_admission

    with FakeLLMServer(lambda _: Hang(seconds=15)) as server:
        extra = ('kanban:\n  dispatch_in_gateway: false\n'
                 'mission_control:\n  max_worker_cost_usd: 0.03\n'
                 '  request_cost_contracts:\n'
                 '    - contract_id: primary\n      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: fake-model\n      max_request_cost_usd: 0.01\n')
        board = Board(tmp_path, server.base_url, extra_config=extra)
        monkeypatch.setenv('NARA_HOME', str(board.nara_home))
        monkeypatch.setenv('NARA_KANBAN_HOME', str(board.nara_home))
        store = MissionStore.open_default()
        store.create(Mission(mission_id='cancel-budget', objective='Work',
                             completion_criteria=['done'], budget={'budget_usd': .03}))
        store.transition('cancel-budget', 'planned')
        store.transition('cancel-budget', 'running')
        key = 'mission:cancel-budget:task:card'
        with closing(connect()) as conn:
            task_id = kanban_db.create_task(conn, title='Card', assignee='default',
                workspace_kind='dir', workspace_path=str(tmp_path), idempotency_key=key)
        store.request_task('cancel-budget', 'card', {'board': 'default', 'idempotency_key': key})
        store.link_task('cancel-budget', 'card', task_id, 'ready')
        db = SessionDB(db_path=board.nara_home / 'state.db')
        try:
            assert [row['task_id'] for row in board.dispatch()['spawned']] == [task_id]
            wait_until(lambda: len(server.requests) == 1, 30, 'first paid request')
            with db._read_ctx() as conn:
                worker = conn.execute('SELECT worker_session_id FROM mission_request_workers '
                                      'WHERE mission_id=?', ('cancel-budget',)).fetchone()[0]
            request = {'mission_id': 'cancel-budget', 'contract_id': 'primary',
                       'ceiling_microusd': 10000}
            entered, release, cancel_started, cancel_done = Event(), Event(), Event(), Event()
            original = kanban_dispatch_admission.require_current_claimed_run

            def held_validation(**kwargs):
                entered.set()
                assert release.wait(5)
                return original(**kwargs)

            monkeypatch.setattr(kanban_dispatch_admission, 'require_current_claimed_run',
                                held_validation)
            with ThreadPoolExecutor(max_workers=2) as pool:
                reservation = pool.submit(db._execute_write,
                                          lambda conn: _reserve(db, conn, worker, request))
                assert entered.wait(5)

                def cancel():
                    cancel_started.set()
                    try:
                        store.transition('cancel-budget', 'cancelled')
                    finally:
                        cancel_done.set()

                cancellation = pool.submit(cancel)
                try:
                    assert cancel_started.wait(5)
                    assert not cancel_done.wait(.15), 'cancellation passed the reservation lock'
                finally:
                    release.set()
                reservation.result(timeout=10)
                cancellation.result(timeout=10)
            monkeypatch.setattr(kanban_dispatch_admission, 'require_current_claimed_run', original)
            with pytest.raises(RuntimeStoreError, match='mission_admission'):
                db._execute_write(lambda conn: _reserve(db, conn, worker, request))
            with db._read_ctx() as conn:
                reserved = conn.execute('SELECT reserved_microusd FROM mission_request_budgets '
                                        'WHERE mission_id=?', ('cancel-budget',)).fetchone()[0]
            assert reserved == 20000 and len(server.requests) == 1
        finally:
            board.kill_workers()
            db.close()


@pytest.mark.live_system_guard_bypass
def test_capped_goal_mode_worker_reserves_judge_and_primary_in_one_mission(tmp_path, monkeypatch):
    def reply(record):
        if record['body']['model'] == 'judge-model':
            return Text('{"outcome":"Complete card","verification":"Kanban receipt"}')
        return Text('Card completed')

    with FakeLLMServer(reply) as server:
        extra = ('kanban:\n  dispatch_in_gateway: false\n'
                 'mission_control:\n  max_worker_cost_usd: 0.05\n'
                 '  request_cost_contracts:\n'
                 '    - contract_id: primary\n      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: fake-model\n      max_request_cost_usd: 0.01\n'
                 '    - contract_id: judge\n      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: judge-model\n      max_request_cost_usd: 0.01\n'
                 'auxiliary:\n  goal_judge:\n    provider: custom\n'
                 f'    base_url: {json.dumps(server.base_url)}\n'
                 '    model: judge-model\n')
        board = Board(tmp_path, server.base_url, extra_config=extra)
        monkeypatch.setenv('NARA_HOME', str(board.nara_home))
        monkeypatch.setenv('NARA_KANBAN_HOME', str(board.nara_home))
        store = MissionStore.open_default()
        store.create(Mission(mission_id='goal-cap', objective='Complete card',
                             completion_criteria=['card done'], budget={'budget_usd': .05}))
        store.transition('goal-cap', 'planned')
        store.transition('goal-cap', 'running')
        key = 'mission:goal-cap:task:card'
        with closing(connect()) as conn:
            task_id = kanban_db.create_task(conn, title='Complete card', assignee='default',
                workspace_kind='dir', workspace_path=str(tmp_path), idempotency_key=key,
                goal_mode=True, goal_max_turns=1)
        store.request_task('goal-cap', 'card', {'board': 'default', 'idempotency_key': key})
        store.link_task('goal-cap', 'card', task_id, 'ready')
        try:
            assert [row['task_id'] for row in board.dispatch()['spawned']] == [task_id]
            wait_until(lambda: any(row['body']['model'] == 'judge-model' for row in server.requests),
                       30, 'contracted goal judge request')
            assert {row['body']['model'] for row in server.requests} == {'judge-model', 'fake-model'}
            from nara_state import SessionDB
            db = SessionDB(db_path=board.nara_home / 'state.db')
            try:
                with db._read_ctx() as conn:
                    mission = conn.execute('SELECT * FROM mission_request_budgets WHERE mission_id=?',
                                           ('goal-cap',)).fetchone()
                    reservations = conn.execute('SELECT * FROM mission_request_reservations WHERE mission_id=?',
                                                ('goal-cap',)).fetchall()
                assert 0 < mission['reserved_microusd'] <= mission['limit_microusd'] == 50000
                assert len(reservations) >= 2
            finally:
                db.close()
        finally:
            board.kill_workers()


@pytest.mark.live_system_guard_bypass
def test_two_kanban_workers_share_one_mission_cost_cap(tmp_path, monkeypatch):
    def reply(record):
        messages = record['body']['messages']
        if messages[-1]['role'] == 'tool':
            return Text('Done')
        return ToolCall('kanban_complete', {'summary': 'Task done'})

    with FakeLLMServer(reply) as server:
        extra = ('kanban:\n'
                 '  dispatch_in_gateway: false\n'
                 '  max_spawn: 2\n'
                 'mission_control:\n'
                 '  max_worker_cost_usd: 0.02\n'
                 '  request_cost_contracts:\n'
                 '    - contract_id: fixed-cent\n'
                 '      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: fake-model\n'
                 '      max_request_cost_usd: 0.01\n')
        board = Board(tmp_path, server.base_url, extra_config=extra)
        monkeypatch.setenv('NARA_HOME', str(board.nara_home))
        monkeypatch.setenv('NARA_KANBAN_HOME', str(board.nara_home))
        store = MissionStore.open_default()
        store.create(Mission(mission_id='shared-cap', objective='Finish two cards',
                             completion_criteria=['both cards done'], budget={'budget_usd': .02}))
        store.transition('shared-cap', 'planned')
        store.transition('shared-cap', 'running')
        task_ids = []
        for index in range(2):
            key = f'mission:shared-cap:task:card-{index}'
            with closing(connect()) as conn:
                task_id = kanban_db.create_task(conn, title=f'Card {index}', assignee='default',
                    workspace_kind='dir', workspace_path=str(tmp_path), idempotency_key=key)
            store.request_task('shared-cap', f'card-{index}', {'board': 'default', 'idempotency_key': key})
            store.link_task('shared-cap', f'card-{index}', task_id, 'ready')
            task_ids.append(task_id)
        try:
            dispatched = board.dispatch()
            assert {row['task_id'] for row in dispatched['spawned']} == set(task_ids), dispatched
            wait_until(lambda: all(board.runs(tid) for tid in task_ids), 30, 'both runs')
            wait_until(lambda: len(server.requests) == 2, 30, 'two admitted HTTP requests')
            from nara_state import SessionDB
            db = SessionDB(db_path=board.nara_home / 'state.db')
            try:
                def both_workers_opened():
                    with db._read_ctx() as conn:
                        return conn.execute('SELECT COUNT(*) FROM mission_request_workers WHERE mission_id=?',
                                            ('shared-cap',)).fetchone()[0] == 2
                wait_until(both_workers_opened, 30, 'two worker budgets')
                with db._read_ctx() as conn:
                    mission = conn.execute('SELECT * FROM mission_request_budgets WHERE mission_id=?',
                                           ('shared-cap',)).fetchone()
                    reservations = conn.execute('SELECT * FROM mission_request_reservations '
                                                'WHERE mission_id=?', ('shared-cap',)).fetchall()
                    workers = conn.execute('SELECT * FROM mission_request_workers WHERE mission_id=?',
                                           ('shared-cap',)).fetchall()
                assert mission is not None
                assert mission['reserved_microusd'] <= mission['limit_microusd'] == 20000
                assert len(reservations) == len(server.requests) == 2
                assert len(workers) == 2
                assert sum(row['reserved_microusd'] for row in workers) == mission['reserved_microusd']
                assert all(row['reserved_microusd'] <= row['limit_microusd'] for row in workers)
            finally:
                db.close()
        finally:
            board.kill_workers()


@pytest.mark.live_system_guard_bypass
@pytest.mark.platforms('posix')
def test_killed_worker_keeps_ambiguous_request_ceiling(tmp_path, monkeypatch):
    with FakeLLMServer(lambda _: Hang(seconds=8)) as server:
        extra = ('kanban:\n  dispatch_in_gateway: false\n'
                 'mission_control:\n  max_worker_cost_usd: 0.01\n'
                 '  request_cost_contracts:\n'
                 '    - contract_id: fixed-cent\n      provider: custom\n'
                 f'      base_url: {json.dumps(server.base_url)}\n'
                 '      model: fake-model\n      max_request_cost_usd: 0.01\n')
        board = Board(tmp_path, server.base_url, extra_config=extra)
        monkeypatch.setenv('NARA_HOME', str(board.nara_home))
        monkeypatch.setenv('NARA_KANBAN_HOME', str(board.nara_home))
        store = MissionStore.open_default()
        store.create(Mission(mission_id='kill-cap', objective='Complete card',
                             completion_criteria=['card done'], budget={'budget_usd': .01}))
        store.transition('kill-cap', 'planned')
        store.transition('kill-cap', 'running')
        key = 'mission:kill-cap:task:card'
        with closing(connect()) as conn:
            task_id = kanban_db.create_task(conn, title='Card', assignee='default',
                workspace_kind='dir', workspace_path=str(tmp_path), idempotency_key=key)
        store.request_task('kill-cap', 'card', {'board': 'default', 'idempotency_key': key})
        store.link_task('kill-cap', 'card', task_id, 'ready')
        try:
            assert [row['task_id'] for row in board.dispatch()['spawned']] == [task_id]
            wait_until(lambda: len(server.requests) == 1, 30, 'first paid request')
            os.kill(int(board.task(task_id)['worker_pid']), signal.SIGKILL)
            for _ in range(3):
                board.dispatch()
                if len(board.runs(task_id)) >= 2:
                    break
            assert len(board.runs(task_id)) >= 2, board.diag(task_id)
            from nara_state import SessionDB
            db = SessionDB(db_path=board.nara_home / 'state.db')
            try:
                def successor_opened():
                    with db._read_ctx() as conn:
                        return conn.execute('SELECT COUNT(*) FROM mission_request_workers WHERE mission_id=?',
                                            ('kill-cap',)).fetchone()[0] == 2
                wait_until(successor_opened, 30, 'replacement worker opened its budget')
                wait_until(lambda: bool(board.events(task_id, 'worker_result')), 30,
                           'replacement worker exhausted the retained mission budget')
                assert len(server.requests) == 1, 'restart must not spend the ambiguous ceiling twice'
                with db._read_ctx() as conn:
                    budget = conn.execute('SELECT * FROM mission_request_budgets WHERE mission_id=?',
                                          ('kill-cap',)).fetchone()
                    reservations = conn.execute('SELECT * FROM mission_request_reservations '
                                                'WHERE mission_id=?', ('kill-cap',)).fetchall()
                assert budget['reserved_microusd'] == budget['limit_microusd'] == 10000
                assert len(reservations) == 1 and reservations[0]['response_status'] is None
                db.close()
                reopened = SessionDB(db_path=board.nara_home / 'state.db')
                try:
                    with reopened._read_ctx() as conn:
                        assert conn.execute('SELECT reserved_microusd FROM mission_request_budgets '
                                            'WHERE mission_id=?', ('kill-cap',)).fetchone()[0] == 10000
                finally:
                    reopened.close()
            finally:
                db.close()
        finally:
            board.kill_workers()
