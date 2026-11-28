"""A study oracle must distinguish actual correct and incorrect file results."""

import json
from pathlib import Path

import pytest

from plugins.mission_control.cli import register_cli, mission_command


def invoke(capsys, *argv):
    import argparse

    parser = argparse.ArgumentParser()
    register_cli(parser)
    code = mission_command(parser.parse_args(list(argv)))
    return code, json.loads(capsys.readouterr().out)


def test_exported_zip_protocol_is_calibrated_before_it_can_be_queued(tmp_path, capsys):
    destination = tmp_path / 'zip-oracle'
    code, result = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(destination),
                          '--model', 'fixture-local')
    assert code == 0 and result['calibration']['passed'], result
    protocol = json.loads(Path(result['protocol_file']).read_text(encoding='utf-8-sig'))
    assert 'cases_file' not in protocol and protocol['curriculum']['validator']
    assert all(term in protocol['objective'] for term in ('manifest.json', 'files', 'total_file_bytes', 'directory_count'))
    assert 'manifest.json' not in protocol['research_objective']
    assert protocol['source_urls'] == ['https://docs.python.org/3/library/zipfile.html']
    assert all(row['observed'] == row['expected'] for row in result['calibration']['probes'])
    assert any(row['expected'] == 0 for row in result['calibration']['probes'])
    assert any(row['expected'] == 1 for row in result['calibration']['probes'])
    assert Path(protocol['curriculum']['brief_file']).is_file()


def test_oracle_grading_requires_exact_inventory_and_real_byte_counts(tmp_path):
    from plugins.mission_control.study_oracle_zip import build_archive, grade_manifest, reference_manifest

    path = tmp_path / 'source.zip'
    build_archive(path, [{'name':'nested/', 'text':''}, {'name':'nested/item.txt', 'text':'ação'},
                         {'name':'root.txt', 'text':'z'}])
    expected = reference_manifest(path)
    assert expected == {'files':['nested/item.txt','root.txt'], 'total_file_bytes':7, 'directory_count':1}
    assert grade_manifest(expected, expected) == 1.0
    assert grade_manifest({**expected, 'files':['root.txt']}, expected) == 0
    assert grade_manifest({**expected, 'total_file_bytes':5}, expected) == 0
    assert grade_manifest({**expected, 'directory_count':True}, expected) == 0


def test_bad_oracle_cannot_publish_a_protocol(tmp_path, capsys, monkeypatch):
    from plugins.mission_control import study_oracle_zip

    monkeypatch.setattr(study_oracle_zip, 'grade_manifest', lambda *args: 1.0)
    destination = tmp_path / 'bad-oracle'
    code, report = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(destination), '--model', 'fixture-local')
    assert code == 1 and 'calibration' in report['message'], report
    assert not destination.exists()


def zip_curriculum():
    span = {'id':'s0000', 'start':0, 'end':66, 'text':'ZipFile.infolist() returns a ZipInfo record for each archive member.'}
    return {'case_id':'validate', 'source':{'spans':[span]}, 'curriculum':{
        'teaching_material':{'explanation':span['text'], 'questions':[
            {'question':'Which ZipFile method returns member metadata records?', 'answer':'ZipFile.infolist()',
             'citations':[span]}]},
        'cases':[
            {'case_id':'dev', 'split':'development', 'group_id':'flat', 'payload':{'members':[{'name':'root.txt','text':'a'}]}},
            {'case_id':'hold', 'split':'transfer', 'group_id':'nested', 'payload':{'members':[
                {'name':'folder/','text':''}, {'name':'folder/item.txt','text':'b'}]}},
            {'case_id':'canary', 'split':'canary', 'group_id':'empty', 'payload':{'members':[]}},
        ]}}


@pytest.mark.parametrize('mutation,passed', [('none', True), ('false_answer', False), ('renamed_topology', False)])
def test_exported_validator_checks_facts_and_structural_independence(tmp_path, capsys, mutation, passed):
    from plugins.mission_control.learning_runner import ProcessEvaluator

    _, prepared = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(tmp_path / 'protocol'), '--model', 'fixture-local')
    protocol = json.loads(Path(prepared['protocol_file']).read_text(encoding='utf-8-sig'))
    case = zip_curriculum()
    if mutation == 'false_answer':
        case['curriculum']['teaching_material']['questions'][0]['answer'] = 'ZipFile.extractall()'
    elif mutation == 'renamed_topology':
        case['curriculum']['cases'][1]['payload'] = {'members':[{'name':'different.txt','text':'new'}]}
    evaluator = ProcessEvaluator(protocol['curriculum']['validator'], tmp_path / 'evidence')
    result = evaluator(None, case)
    assert result['score'] == float(passed), result
    receipt = json.loads(Path(result['evidence'][0]['path']).read_text(encoding='utf-8-sig'))
    assert receipt['passed'] is passed and receipt['calibration']['passed']


@pytest.mark.parametrize('status,cost', [('unknown', None), (None, None), ('estimated', 0.25)])
def test_terminal_oracle_keeps_unpriced_usage_unknown(tmp_path, monkeypatch, status, cost):
    from plugins.mission_control import study_oracle_zip as oracle

    monkeypatch.chdir(tmp_path)
    def run_agent(*args):
        Path('manifest.json').write_text(json.dumps(oracle.reference_manifest(Path('source.zip'))))
        Path('usage.json').write_text('{}')
        Path('agent.stdout').write_text('complete')
        Path('agent.stderr').write_text('')
        return {'cost_status': status, 'total_including_auxiliary': {'estimated_cost_usd': 0.25}}
    monkeypatch.setattr(oracle, '_run_agent', run_agent)
    result = oracle.execute_case({'candidate': None, 'case': {'case_id': 'cost', 'members': []}},
                                 {'model': 'fixture', 'runtime_identity': {}})
    assert result['score'] == 1
    if cost is None:
        assert 'cost_usd' not in result
    else:
        assert result['cost_usd'] == cost


def test_owned_gateway_is_reaped_when_case_execution_raises(tmp_path):
    import os
    import sys
    from plugins.mission_control.study_oracle_zip import owned_gateway

    program = tmp_path / 'gateway.py'
    program.write_text('import os,json,threading\nfrom pathlib import Path\n'
                       'Path("gateway_state.json").write_text(json.dumps({"pid":os.getpid(),"gateway_state":"running"}))\n'
                       'threading.Event().wait(60)\n', encoding='utf-8')
    with pytest.raises(ValueError, match='case failed'):
        with owned_gateway([sys.executable, str(program)], dict(os.environ), tmp_path) as child:
            assert child.poll() is None
            raise ValueError('case failed')
    assert child.poll() is not None


def test_missing_citation_feedback_identifies_question_without_revealing_cases(tmp_path, capsys):
    from plugins.mission_control.learning_runner import ProcessEvaluator

    _, prepared = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(tmp_path / 'oracle'), '--model', 'fixture')
    protocol = json.loads(Path(prepared['protocol_file']).read_text(encoding='utf-8-sig'))
    case = zip_curriculum()
    question = {'question': 'Which ZipInfo attribute holds uncompressed bytes?', 'answer': 'file_size',
                'citations': case['source']['spans']}
    case['curriculum']['teaching_material']['questions'].append(question)
    evaluator = ProcessEvaluator(protocol['curriculum']['validator'], tmp_path / 'evidence')
    rejected = evaluator(None, case)
    assert rejected['score'] == 0
    assert question['question'] in rejected['feedback']
    assert 'file_size' in rejected['feedback'] and 's0000' in rejected['feedback']
    assert 'omit' in rejected['feedback']
    assert 'root.txt' not in rejected['feedback'] and 'folder/item.txt' not in rejected['feedback']
    case['curriculum']['teaching_material']['questions'].pop()
    assert evaluator(None, case)['score'] == 1


def test_zip_citation_feedback_names_visible_candidate_spans(tmp_path, capsys):
    from plugins.mission_control.learning_runner import ProcessEvaluator

    _, prepared = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(tmp_path / 'oracle'), '--model', 'fixture')
    protocol = json.loads(Path(prepared['protocol_file']).read_text(encoding='utf-8-sig'))
    case = zip_curriculum()
    case['source']['spans'].append({'id': 's0001', 'start': 67, 'end': 114,
                                    'text': 'ZipInfo.file_size stores uncompressed bytes.'})
    case['curriculum']['teaching_material']['questions'].append({
        'question': 'Which ZipInfo attribute holds uncompressed bytes?',
        'answer': 'file_size', 'citations': [case['source']['spans'][0]]})
    evaluator = ProcessEvaluator(protocol['curriculum']['validator'], tmp_path / 'evidence')
    rejected = evaluator(None, case)
    assert rejected['score'] == 0
    assert 's0001' in rejected['feedback'] and 's0000' in rejected['feedback']
    assert 'root.txt' not in rejected['feedback']


def test_zip_citation_accepts_markdown_escaped_api_name(tmp_path, capsys):
    from plugins.mission_control.learning_runner import ProcessEvaluator

    _, prepared = invoke(capsys, 'study-oracle-prepare', 'zip-manifest', str(tmp_path / 'oracle'), '--model', 'fixture')
    protocol = json.loads(Path(prepared['protocol_file']).read_text(encoding='utf-8-sig'))
    case = zip_curriculum()
    escaped = {'id': 's0001', 'start': 67, 'end': 115,
               'text': 'ZipInfo.file\\_size stores uncompressed bytes.'}
    case['source']['spans'].append(escaped)
    case['curriculum']['teaching_material']['questions'].append({
        'question': 'Which ZipInfo attribute holds uncompressed bytes?',
        'answer': 'file_size', 'citations': [escaped]})
    evaluator = ProcessEvaluator(protocol['curriculum']['validator'], tmp_path / 'evidence')
    assert evaluator(None, case)['score'] == 1


def test_native_tool_trace_distinguishes_text_claim_from_tool_execution():
    from plugins.mission_control.study_oracle_zip import _tool_trace

    claim = _tool_trace([{'role': 'user', 'content': 'Write manifest.json'},
                         {'role': 'assistant', 'content': 'I wrote manifest.json'}])
    assert claim['tool_call_count'] == 0 and claim['tool_result_count'] == 0
    executed = _tool_trace([{'role': 'assistant', 'tool_calls': [
        {'id': 'call-1', 'function': {'name': 'terminal', 'arguments': 'private input'}}]},
        {'role': 'tool', 'tool_call_id': 'call-1', 'content': 'Done'}])
    assert executed['tool_call_count'] == 1 and executed['tool_result_count'] == 1
    assert executed['tool_names'] == ['terminal']
    assert 'private input' not in json.dumps(executed)


def test_native_tool_trace_reads_persisted_session_without_raw_arguments(tmp_path, monkeypatch):
    from nara_state import SessionDB
    from plugins.mission_control.study_oracle_zip import _archive_tool_trace

    home = tmp_path / 'profile'
    home.mkdir()
    with SessionDB(db_path=home / 'state.db') as db:
        db.create_session('zip-session', 'oneshot', model='fixture')
        db.append_message('zip-session', 'assistant', 'I wrote manifest.json')
        db.append_message('zip-session', 'assistant', '', tool_calls=[
            {'id': 'call-1', 'type': 'function', 'function': {'name': 'terminal', 'arguments': '{"secret":"do not archive"}'}}])
        db.append_message('zip-session', 'tool', 'Done', tool_name='terminal', tool_call_id='call-1')
    monkeypatch.chdir(tmp_path)
    summary = _archive_tool_trace(home, {'session_id': 'zip-session'})
    assert summary['state'] == 'available'
    assert summary['tool_call_count'] == 1 and summary['tool_result_count'] == 1
    assert summary['tool_names'] == ['terminal']
    archived = (tmp_path / 'agent-tool-trace.json').read_text(encoding='utf-8')
    assert 'do not archive' not in archived
    recovered = _archive_tool_trace(home, {'session_id': None})
    assert recovered['state'] == 'available' and recovered['session_id'] == 'zip-session'


def test_native_timeout_archives_trace_and_partial_output(tmp_path, monkeypatch):
    import subprocess
    from contextlib import contextmanager
    from nara_state import SessionDB
    from plugins.mission_control import study_oracle_zip as oracle

    home = tmp_path / 'profile'
    home.mkdir()
    with SessionDB(db_path=home / 'state.db') as db:
        db.create_session('slow-session', 'oneshot', model='fixture')
        db.append_message('slow-session', 'user', 'inspect ZIP')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv('NARA_HOME', str(home))

    @contextmanager
    def fake_gateway(*_args):
        yield object()

    def fake_run(cmd, **_kwargs):
        raise subprocess.TimeoutExpired(cmd, 110, output=b'partial output', stderr=b'partial error')

    monkeypatch.setattr(oracle, 'owned_gateway', fake_gateway)
    monkeypatch.setattr(oracle.subprocess, 'run', fake_run)
    with pytest.raises(RuntimeError, match='timed out after 110 seconds') as failure:
        oracle._run_agent({'model': 'fixture', 'base_url': 'http://localhost',
                           'runtime_root': str(tmp_path)}, 'private prompt', None)
    assert 'private prompt' not in str(failure.value)
    assert 'no task score assigned' in str(failure.value)
    trace = json.loads((tmp_path / 'agent-tool-trace.json').read_text(encoding='utf-8'))
    assert trace['state'] == 'available' and trace['session_id'] == 'slow-session'
    assert trace['tool_call_count'] == 0
    assert (tmp_path / 'agent.stdout').read_text() == 'partial output'
    assert (tmp_path / 'agent.stderr').read_text() == 'partial error'
