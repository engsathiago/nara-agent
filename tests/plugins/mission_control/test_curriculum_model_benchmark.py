"""Calibrated frozen curriculum comparators accept valid work and reject false independence."""

import copy
import json
from pathlib import Path

import pytest

from evals.model_comparison.curriculum_benchmark import prepare
from plugins.mission_control.learning_runner import ProcessEvaluator
from plugins.mission_control.study_curriculum import INSTRUCTIONS
from plugins.mission_control.study_curriculum_schema import curriculum_schema
from plugins.mission_control.study_oracles import _brief


def examples(source_span=False):
    quote = 'ZipFile.infolist returns member metadata. ZipInfo.is_dir identifies directories. ZipInfo.file_size is uncompressed bytes.'
    source = {'spans': [{'id': 's0001', 'text': quote, 'start': 0, 'end': len(quote)}]}
    brief = _brief()
    # Exercise archived raw-member proposals independently of the current compiler.
    brief.pop('case_compiler')
    brief['version'] = 3
    text = {'type': 'string', 'minLength': 0, 'maxLength': 4096}
    member = {'type': 'object', 'additionalProperties': False, 'required': ['name', 'text'],
              'properties': {'name': {**text, 'minLength': 1, 'maxLength': 160}, 'text': text}}
    brief['payload_schema'] = {'type': 'object', 'additionalProperties': False, 'required': ['members'],
                               'properties': {'members': {'type': 'array', 'minItems': 0, 'maxItems': 8,
                                                          'items': member}}}
    if not source_span:
        brief.pop('teaching_schema')
        brief['teaching_contract'] = 'Quote one relevant supplied span exactly; use the listed questions.'
    request = {'kind': 'curriculum_request', 'input': {'objective': 'Inspect ZIP archives', 'source': source, 'brief': brief},
               'instructions': INSTRUCTIONS.replace('payload_json', 'payload'),
               'schema': curriculum_schema(source['spans'], brief['payload_schema'], brief.get('teaching_schema')), 'max_tokens': 8192}
    payloads = [[{'name': 'a.txt', 'text': 'abc'}, {'name': 'dir/', 'text': ''},
                 {'name': 'dir/b.txt', 'text': 'ação'}],
                [{'name': 'deep/branch/c.txt', 'text': 'new'}], []]
    proposal = {'explanation': quote, 'questions': [{'question': brief['questions'][0], 'answer': 'infolist',
                   'source_span_ids': ['s0001']}], 'decline_reason': '',
                'cases': [{'case_id': split, 'split': split, 'group_id': group, 'payload': {'members': rows}}
                          for split, group, rows in zip(('development', 'transfer', 'canary'), ('mixed', 'deep', 'empty'), payloads)]}
    if source_span:
        proposal.pop('explanation')
        proposal['explanation_source_span_id'] = 's0001'
    return request, proposal


def grader(tmp_path, source_span=False):
    request, proposal = examples(source_span)
    path = tmp_path / 'request.json'
    path.write_text(json.dumps(request), encoding='utf-8')
    spec = prepare(path, ['fixture'], tmp_path / 'grader.py')
    path.unlink()
    return ProcessEvaluator(spec['evaluator'], tmp_path / 'evidence'), spec['cases'][0], proposal


@pytest.mark.parametrize('source_span', [False, True])
def test_frozen_validator_bundle_operates_without_live_repository_imports(tmp_path, monkeypatch, source_span):
    evaluator, case, proposal = grader(tmp_path, source_span)
    poison = tmp_path / 'poison' / 'plugins'
    poison.mkdir(parents=True)
    (poison / '__init__.py').write_text("raise RuntimeError('unfrozen dependency used')\n", encoding='utf-8')
    monkeypatch.setenv('PYTHONPATH', str(poison.parent))
    result = evaluator(None, {**case, 'response': proposal})
    assert result['score'] == 1
    report = json.loads(Path(result['evidence'][0]['path']).read_bytes())
    assert report['calibration']['passed']
    assert 'plugins/mission_control/study_oracle_zip.py' in report['validator_sources']
    assert report['validation']['accepted_cases'] == 3


@pytest.mark.parametrize('source_span', [False, True])
@pytest.mark.parametrize('error', ['duplicate', 'renamed_topology', 'wrong_fact', 'invented_citation'])
def test_frozen_comparator_rejects_incorrect_curricula(tmp_path, error, source_span):
    evaluator, case, original = grader(tmp_path, source_span)
    proposal = copy.deepcopy(original)
    if error == 'duplicate':
        proposal['cases'][1]['payload'] = proposal['cases'][0]['payload']
    elif error == 'renamed_topology':
        proposal['cases'][1]['payload'] = {'members': [
            {'name': 'different.txt', 'text': 'different content'}, {'name': 'other/', 'text': ''},
            {'name': 'other/item.txt', 'text': 'x'}]}
    elif error == 'wrong_fact':
        proposal['questions'][0]['answer'] = 'extractall'
    else:
        proposal['questions'][0]['source_span_ids'] = ['invented']
    result = evaluator(None, {**case, 'response': proposal})
    assert result['score'] == 0 and result['feedback']


def test_current_contract_reuses_frozen_source_with_current_generator_schema(tmp_path):
    from plugins.mission_control.study_curriculum_correction import CORRECTION_INSTRUCTION
    from plugins.mission_control.study_source_context import CONTEXT_INSTRUCTION
    from plugins.mission_control.study_teaching_schema import INSTRUCTION as TEACHING_INSTRUCTION

    request, _ = examples(source_span=True)
    request['schema_version'] = 4
    request['instructions'] = 'Archived original generator. ' + CONTEXT_INSTRUCTION + CORRECTION_INSTRUCTION + TEACHING_INSTRUCTION
    original = json.dumps(request).encode()
    path = tmp_path / 'archived.json'
    path.write_bytes(original)
    spec = prepare(path, ['fixture'], tmp_path / 'grader.py', use_current_contract=True)
    assert spec['cases'][0]['input'] == request['input']
    assert (tmp_path / 'frozen-source-request.json').read_bytes() == original
    assert spec['instructions'].startswith('Design source-grounded teaching material')
    assert 'concrete exercise family' in spec['instructions']
    group = spec['json_schema']['properties']['cases']['items']['properties']['group_id']
    assert 'Concrete exercise family' in group['description']
    assert spec['json_schema']['properties']['cases']['items']['properties']['payload']['type'] == 'object'


def test_current_contract_rejects_archive_without_matching_generation_version(tmp_path):
    request, _ = examples(source_span=True)
    path = tmp_path / 'old.json'
    path.write_text(json.dumps(request), encoding='utf-8')
    with pytest.raises(ValueError, match='archived v4 contextual ZIP request'):
        prepare(path, ['fixture'], tmp_path / 'grader.py', use_current_contract=True)
    assert not (tmp_path / 'grader.py').exists()
