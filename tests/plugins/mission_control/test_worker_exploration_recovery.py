"""A crash between canonical reservation and binding commit never buys another challenger."""

from contextlib import closing

import pytest

from plugins.mission_control import specialist_dispatch
from plugins.mission_control.specialist_bindings import canonical, digest
from plugins.mission_control.store import MissionStore
from plugins.plugin_storage import plugin_db
from tests.plugins.mission_control.test_joint_selection import GOAL_A, host_snapshot
from tests.plugins.mission_control.test_worker_exploration import (
    exploration_profile as fixture_base, bootstrap,
)


@pytest.fixture
def recovery_profile(tmp_path, monkeypatch):
    return fixture_base.__wrapped__(tmp_path, monkeypatch)


def test_reservation_survives_binding_rollback_without_dispatch_or_extra_credit(recovery_profile, monkeypatch):
    bootstrap(recovery_profile)
    _, _, hook, _ = recovery_profile
    env, caps = host_snapshot()
    call = 'reserved-before-binding'
    args = {'tasks': [{'goal': GOAL_A, 'context': 'frozen public input', 'task_category': 'metrics',
                      'execution': 'scoped_terminal', 'memory_ids': ['numbers'], 'required_tools': ['terminal']}]}

    def invoke(value):
        return hook(tool_name='delegate_task', session_id='parent', tool_call_id=call,
                    execution_environment=env, execution_capabilities=caps, args=value)

    original = specialist_dispatch._specialist
    calls = []

    def crash_after_reservation(*values, **kwargs):
        calls.append(True)
        if len(calls) == 2:
            raise OSError('injected interruption after reservation before binding commit')
        return original(*values, **kwargs)

    monkeypatch.setattr(specialist_dispatch, '_specialist', crash_after_reservation)
    failed = invoke(args)
    assert failed['action'] == 'error' and 'injected interruption' in failed['message']
    store = MissionStore.open_default()
    mission = store.get('ordinary')
    identity = digest(canonical(['parent', call, 0]))
    reservation = mission.worker_exploration['reservations'][identity]
    assert reservation['receipt']['status'] == 'reserved'
    assert reservation['receipt']['challengers_reserved'] == 1
    # Hook preparation returned no executable task batch and admitted no new worker.
    assert len(mission.leases) == 3
    assert len(mission.worker_exploration['baselines']) == 3
    binding_id = digest(canonical(['parent', call]))
    with closing(plugin_db('mission-control', 'specialist-bindings.db')) as db:
        assert db.execute('SELECT id FROM bindings WHERE id=?', (binding_id,)).fetchone() is None
        assert db.execute('SELECT token FROM task_bindings WHERE binding_id=?', (binding_id,)).fetchall() == []

    monkeypatch.setattr(specialist_dispatch, '_specialist', original)
    changed = {'tasks': [{**args['tasks'][0], 'context': 'a different problem'}]}
    refused = invoke(changed)
    assert refused['action'] == 'error' and 'reservation request changed' in refused['message']
    assert store.get('ordinary').worker_exploration['reservations'][identity] == reservation
    recovered = invoke(args)
    assert recovered['action'] == 'modify' and len(recovered['args']['tasks']) == 2
    replay = invoke(args)
    assert replay == recovered
    latest = store.get('ordinary')
    assert latest.worker_exploration['reservations'][identity] == reservation
    assert sum(row['receipt']['status'] == 'reserved' for row in latest.worker_exploration['reservations'].values()) == 1
    assert len(latest.leases) == 3  # Execution remains the native caller's separate responsibility.
