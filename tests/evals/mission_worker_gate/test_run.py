"""The real Kanban worker attempt carries chat mission provenance to its effects."""

import pytest

from evals.mission_worker_gate.run import run, run_crash_recovery


@pytest.mark.platforms('posix')
def test_native_chat_mission_has_independently_verified_worker_evidence(tmp_path):
    report = run(tmp_path / 'worker-gate')
    assert report['status'] == 'passed', report
    assert report['mission_status'] == 'completed'
    assert report['run_outcome'] == 'completed'
    assert report['worker_exit_code'] == 0
    assert report['worker_admission_status'] == 'terminal'
    assert report['read_effect_receipt_id'].startswith('tool:')
    assert report['artifact_id'].startswith('sha256:')
    assert report['verification_status'] == 'pass'


@pytest.mark.platforms('posix')
def test_killed_gate_recovers_confirmed_worker_effects_without_reexecution(tmp_path):
    report = run_crash_recovery(tmp_path / 'crash-gate')
    assert report['status'] == 'passed', report
    assert report['crash_point'] == 'after_worker_effects_before_verification'
    assert report['restarted_owner_pid'] != report['original_owner_pid']
    assert report['restarted_gateway_instance_id'] != report['original_gateway_instance_id']
    assert report['mission_status'] == 'completed'
    assert report['worker_attempt_count'] == 1
    assert report['confirmed_effect_count'] == 3
    assert report['verification_status'] == 'pass'


@pytest.mark.platforms('posix')
def test_worker_retries_same_mission_after_file_write_before_receipt_settlement(tmp_path):
    from evals.mission_worker_gate.mid_write import run_mid_write_recovery

    report = run_mid_write_recovery(tmp_path / 'mid-write-gate')
    assert report['crash_point'] == 'after_write_file_before_receipt_settlement'
    assert report['restarted_gateway_instance_id'] != report['original_gateway_instance_id']
    assert report['completed_run_id'] != report['crashed_run_id']
    assert report['worker_attempt_count'] == 2
    assert report['write_effect_count'] == 1
    assert report['reconciled_write_receipt_id'].startswith('tool:')
    assert report['confirmed_effect_count'] == 3
    assert report['mission_status'] == 'completed'
    assert report['verification_status'] == 'pass'


@pytest.mark.platforms('posix')
def test_worker_retries_browser_task_without_repeating_confirmed_post(tmp_path, monkeypatch):
    import os
    from evals.mission_worker_gate.mid_browser import run_mid_browser_recovery

    executable = os.environ.get('NARA_E2E_BROWSER', '')
    if not executable or executable == '1':
        pytest.skip('this browser gate requires NARA_E2E_BROWSER=/path/to/chromium')
    monkeypatch.setenv('NARA_BROWSER_GATE_CHROMIUM', executable)
    report = run_mid_browser_recovery(tmp_path / 'mid-browser-gate')
    assert report['status'] == 'passed', report
    assert report['crash_point'] == 'after_browser_post_before_receipt_settlement'
    assert report['restarted_owner_pid'] != report['original_owner_pid']
    assert report['completed_run_id'] != report['crashed_run_id']
    assert report['worker_attempt_count'] == 2
    assert report['dispatch_held_while_unresolved'] is True
    assert report['independent_submissions'] == 1
    assert report['reconciled_browser_receipt_id'].startswith('tool:')
    assert report['artifact_id'].startswith('sha256:')
    assert report['mission_status'] == 'completed'
    assert report['verification_status'] == 'pass'
