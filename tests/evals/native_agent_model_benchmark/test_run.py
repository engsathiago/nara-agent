"""Native model results must follow file and tool evidence, not worker claims."""

import json
from pathlib import Path

from evals.native_agent_model_benchmark.cases import CASES, validate_cases
from evals.native_agent_model_benchmark.run import audit_case, digest, summarize, verify_archive
from plugins.mission_control.study_oracle_zip import build_archive, reference_manifest


def _receipt(folder, case, *, observed, score):
    folder.mkdir()
    archive = build_archive(folder / 'source.zip', case['members'])
    if observed is not None:
        (folder / 'manifest.json').write_text(json.dumps(observed))
    trace = {'state': 'available', 'tool_call_count': 2, 'tool_result_count': 2,
             'tool_names': ['terminal', 'terminal'], 'session_id': 'test-session'}
    (folder / 'agent-tool-trace.json').write_text(json.dumps(trace))
    (folder / 'evaluation.json').write_text(json.dumps({
        'case_id': case['case_id'], 'model': 'fixture-model', 'score': score,
        'observed': observed, 'expected': reference_manifest(archive),
        'archive_sha256': digest(archive), 'tool_trace': trace,
        'completion_mode': 'normal', 'usage': {'turn_exit_reason': 'text_response',
            'total_tokens': 42, 'cost_status': 'unknown',
            'total_including_auxiliary': {'estimated_cost_usd': 0.0}}}))
    request = {'case': case, 'model': 'fixture-model', 'model_digest': 'digest-a', 'repeat': 1}
    return request, {'status': 'scored', 'score': score}


def test_native_benchmark_requires_real_archive_json_and_terminal_trace(tmp_path):
    case = validate_cases(CASES)[1]
    folder = tmp_path / 'good'
    request, worker = _receipt(folder, case, observed={
        'files': ['docs/ação.txt', 'root.txt'], 'total_file_bytes': 10,
        'directory_count': 1}, score=1.0)
    row = audit_case(folder, request, worker, elapsed_seconds=1.25, process_exit_code=0)
    assert row['status'] == 'scored' and row['native_score'] == 1.0
    assert row['terminal_calls'] == 2 and row['cost_status'] == 'unknown'
    assert row['estimated_cost_usd'] is None and row['evidence_sha256']['source.zip'] == digest(folder / 'source.zip')
    (folder / 'source.zip').write_bytes(b'not a ZIP')
    tampered = audit_case(folder, request, worker, elapsed_seconds=1.25, process_exit_code=0)
    assert tampered['status'] == 'unscored' and tampered['error_type'] == 'EvidenceMismatch'
    build_archive(folder / 'source.zip', case['members'])
    (folder / 'agent-tool-trace.json').write_text(json.dumps({**json.loads(
        (folder / 'agent-tool-trace.json').read_text()), 'tool_names': ['terminal', 'other']}))
    tampered_trace = audit_case(folder, request, worker, elapsed_seconds=1.25, process_exit_code=0)
    assert tampered_trace['status'] == 'unscored' and tampered_trace['error_type'] == 'EvidenceMismatch'


def test_bounded_task_failure_is_zero_but_missing_worker_is_unscored(tmp_path):
    case = validate_cases(CASES)[0]
    folder = tmp_path / 'failed-task'
    request, worker = _receipt(folder, case, observed=None, score=0.0)
    row = audit_case(folder, request, worker, elapsed_seconds=2, process_exit_code=0)
    assert row['status'] == 'scored' and row['native_score'] == 0.0
    missing = audit_case(folder, request, None, elapsed_seconds=2, process_exit_code=-15)
    assert missing['status'] == 'unscored' and 'native_score' not in missing
    model = {'name': 'fixture-model', 'digest': 'digest-a'}
    aggregate = summarize([row, missing], [model])
    assert aggregate['models'][0]['scored'] == 1 and aggregate['models'][0]['unscored'] == 1
    assert aggregate['models'][0]['native_success_rate_on_scored_cases'] == 0.0
    assert aggregate['auto_promoted'] is False
