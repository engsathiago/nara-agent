"""The real Kanban worker attempt carries chat mission provenance to its effects."""

import pytest

from evals.mission_worker_gate.run import run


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
