"""Native model results must follow file and tool evidence, not worker claims."""

import json
from pathlib import Path
import zipfile

import pytest

from evals.native_agent_model_benchmark.cases import CASES, validate_cases
from evals.native_agent_model_benchmark.import_gaps import CATEGORY, audit_failures, import_gaps
from evals.native_agent_model_benchmark.run import audit_case, digest, summarize, verify_archive
from plugins.mission_control.competence import CompetenceRegistry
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


def _audited_suite(root):
    root.mkdir()
    cases = validate_cases(CASES)
    models = [{'name': 'fixture-model', 'digest': 'digest-a'}]
    protocol = {'schema_version': 1, 'task_family': 'zip-manifest', 'cases': cases,
                'models': models, 'repeats': 1, 'calibration': {'passed': True}}
    (root / 'protocol.json').write_text(json.dumps(protocol))
    rows = []
    for index, case in enumerate(cases):
        folder = root / 'model-00' / 'repeat-01' / f'case-{index:02d}'
        folder.parent.mkdir(parents=True, exist_ok=True)
        request, worker = _receipt(folder, case, observed=None, score=0.0)
        (folder / 'request.json').write_text(json.dumps(request))
        if index == 2:
            # A missing worker receipt is not a measured failure.
            row = audit_case(folder, request, None, elapsed_seconds=1.0, process_exit_code=-15)
        else:
            (folder / 'worker-result.json').write_text(json.dumps(worker))
            row = audit_case(folder, request, worker, elapsed_seconds=1.0, process_exit_code=0)
        rows.append(row)
    (root / 'summary.json').write_text(json.dumps({
        'protocol_sha256': digest(root / 'protocol.json'), 'results': rows,
        'aggregate': summarize(rows, models)}))
    return root


def test_import_only_audited_failures_into_isolated_profile_and_dedupe(tmp_path):
    root = _audited_suite(tmp_path / 'benchmark')
    assert len(audit_failures(root)) == 2

    first = import_gaps(root)
    second = import_gaps(root)

    registry = CompetenceRegistry(root / 'competence-profile' / 'plugin-data' /
                                  'mission-control' / 'competence.db')
    gaps = registry.gaps('open')
    assert first['category'] == CATEGORY and len(first['imported_gap_ids']) == 2
    assert second['imported_gap_ids'] == [] and len(second['existing_gap_ids']) == 2
    assert len(gaps) == 2 and registry.current() == []
    assert all(gap['evidence_artifact_ids'] for gap in gaps)
    assert first['study_started'] is False and first['skills_activated'] is False
    artifacts = root / 'competence-profile' / 'plugin-data' / 'mission-control' / 'artifacts'
    for gap in gaps:
        evidence = gap['evidence_artifact_ids'][0].split(':', 1)[1]
        with zipfile.ZipFile(artifacts / evidence[:2] / evidence) as archive:
            assert 'protocol.json' in archive.namelist()
            assert 'repeat-01/agent-tool-trace.json' in archive.namelist()


def test_import_rejects_changed_evidence_before_writing_profile(tmp_path, monkeypatch):
    root = _audited_suite(tmp_path / 'benchmark')
    archive = root / 'model-00' / 'repeat-01' / 'case-00' / 'source.zip'
    archive.write_bytes(b'changed')

    monkeypatch.setenv('NARA_HOME', str(root / 'competence-profile'))
    with pytest.raises(ValueError, match='active Nara profile'):
        import_gaps(root)
    monkeypatch.delenv('NARA_HOME')
    with pytest.raises(ValueError, match='evidence changed|summary was edited'):
        import_gaps(root)
    assert not (root / 'competence-profile').exists()
