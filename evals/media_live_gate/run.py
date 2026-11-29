"""Measure Nara's real local media pipeline without promoting learned skills."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import signal
import shutil
import subprocess
import sys

from nara_constants import reset_nara_home_override, set_nara_home_override
from plugins.mission_control.learning_fabric import LearningFabric
from plugins.mission_control.learning_github_source import _check_cited_source
from plugins.mission_control.learning_media import extract_local_media
from plugins.mission_control.learning_video_ocr import extract_video_local, extract_video_screen_text


REPO = Path(__file__).resolve().parents[2]


def _write_json(path: Path, value: dict) -> str:
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2).encode('utf-8')
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def _profile(output: Path, model: str | None, stt_model: str | None) -> Path:
    home = output / 'profile'
    home.mkdir()
    config = {}
    if stt_model:
        config['stt'] = {'local': {'model': stt_model}}
    if model:
        source = REPO / 'extensions/nara_temporal_memory/nara_temporal'
        shutil.copytree(source, home / 'plugins/nara_temporal')
        config.update({'model': {'provider': 'custom', 'default': model,
                                 'base_url': 'http://127.0.0.1:11434/v1', 'api_key': 'local-eval'},
                       'memory': {'provider': 'nara_temporal'},
                       'auxiliary': {'transient_retries': 0,
                                     'nara_media_study': {'reasoning_effort': 'none'}}})
    if config:
        _write_json(home / 'config.yaml', config)
    return home


def _source_receipt(source: dict) -> dict:
    metadata = source['metadata']
    frame = metadata.get('frame_ocr') or {}
    speech = metadata.get('local_extraction') or {}
    return {'source_id': source['source_id'], 'source_hash': source['source_hash'],
            'modality': source['modality'], 'extraction_status': source['extraction_status'],
            'transcript_hash': source['transcript_hash'],
            'speech_provider': speech.get('provider'),
            'speech_timing': speech.get('timing', {}).get('status'),
            'speech_error': metadata.get('local_extraction_error'),
            'frame_ocr_status': frame.get('status'), 'frame_ocr_provider': frame.get('provider'),
            'frame_count': frame.get('sampled_frames', 0),
            'frame_evidence_count': len(frame.get('evidence', [])),
            'frame_error': metadata.get('frame_ocr_error'),
            'extracted_text_sha256': hashlib.sha256((source['extracted_text'] or '').encode()).hexdigest(),
            'local_extraction_gate': (
                source['extraction_status'] == 'transcribed_local'
                and (source['modality'] == 'audio' or frame.get('status') == 'complete')
            )}


def extract_evidence(fabric: LearningFabric, media: Path, *, modality: str,
                     language: str, transcript: Path | None = None) -> dict:
    source = fabric.ingest_file(media, modality=modality, transcript_path=transcript)
    source_id = source['source_id']
    error = None
    try:
        if modality == 'video' and transcript is not None:
            source = extract_video_screen_text(fabric, source_id)
        elif modality == 'video':
            source = extract_video_local(fabric, source_id, language=language)
        elif transcript is None:
            source = extract_local_media(fabric, source_id, language=language)
    except ValueError as exc:
        error = str(exc)
        source = fabric.source(source_id)
    _check_cited_source(source)
    receipt = _source_receipt(source)
    receipt['extraction_error'] = error
    return receipt


def _stop_process(child: subprocess.Popen) -> None:
    if child.poll() is not None:
        return
    try:
        if os.name == 'posix':
            os.killpg(child.pid, signal.SIGTERM)
        else:
            child.terminate()
    except ProcessLookupError:
        return
    try:
        child.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == 'posix':
            os.killpg(child.pid, signal.SIGKILL)
        else:
            child.kill()
        child.wait(timeout=5)


def _run_mission(home: Path, output: Path, label: str, args: list[str], *, timeout: int) -> dict:
    env = {key: value for key, value in os.environ.items()
           if key in {'PATH', 'PYTHONPATH', 'SYSTEMROOT', 'WINDIR', 'TZ', 'LANG'}}
    env['NARA_HOME'] = str(home)
    env['PYTHONPATH'] = os.pathsep.join(filter(None, [str(REPO), env.get('PYTHONPATH')]))
    command = [sys.executable, '-m', 'nara_cli.main', 'mission', *args]
    stdout_path, stderr_path = output / f'{label}.stdout', output / f'{label}.stderr'
    with stdout_path.open('w', encoding='utf-8') as stdout, stderr_path.open('w', encoding='utf-8') as stderr:
        child = subprocess.Popen(command, cwd=REPO, env=env, stdout=stdout, stderr=stderr,
                                 start_new_session=os.name == 'posix')
        try:
            exit_code = child.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop_process(child)
            return {'status': 'inconclusive', 'error_type': 'Timeout', 'timeout_seconds': timeout}
    if exit_code:
        return {'status': 'failed', 'error_type': 'CLIExit', 'exit_code': exit_code}
    try:
        payload = json.loads(stdout_path.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        return {'status': 'failed', 'error_type': 'InvalidCLIReceipt'}
    return payload if isinstance(payload, dict) else {'status': 'failed', 'error_type': 'InvalidCLIReceipt'}


def run(media: Path, output: Path, *, modality: str, language: str = 'pt',
        transcript: Path | None = None, objective: str | None = None,
        model: str | None = None, stt_model: str | None = None, cases_file: Path | None = None,
        evaluator: Path | None = None, development_cases: tuple[str, ...] = (),
        timeout: int = 180) -> dict:
    if modality not in {'audio', 'video'} or not media.is_file():
        raise ValueError('provide an existing local audio or video file')
    if not 30 <= timeout <= 900:
        raise ValueError('timeout must be between 30 and 900 seconds')
    if bool(model) != bool(objective):
        raise ValueError('model and objective must be supplied together')
    if any((cases_file, evaluator, development_cases)) and not all(
            (cases_file, evaluator, development_cases, model)):
        raise ValueError('evaluation requires model, cases-file, evaluator and development-case')
    if output.exists():
        raise ValueError('output directory must not already exist')
    output.mkdir(parents=True)
    home = _profile(output, model, stt_model)
    token = set_nara_home_override(home)
    try:
        fabric = LearningFabric.open_default()
        extraction = extract_evidence(fabric, media, modality=modality,
                                      language=language, transcript=transcript)
        report = {'schema_version': 1, 'kind': 'nara.media_live_gate',
                  'media_name': media.name, 'media_sha256': extraction['source_hash'],
                  'stt_model_requested': stt_model or 'base',
                  'extraction': extraction, 'study_status': 'not_run',
                  'transfer_status': 'not_run', 'promotion_ready': False,
                  'skill_activated': False}
        if model and fabric.source(extraction['source_id'])['extracted_text']:
            study = _run_mission(home, output, 'study',
                                 ['learn-media-study', extraction['source_id'],
                                  '--objective', objective], timeout=timeout)
            report['study_status'] = study.get('status', 'failed')
            report['study_evidence_sha256'] = study.get('evidence', {}).get('sha256')
            candidate = study.get('candidate') or {}
            report['candidate_id'] = candidate.get('candidate_id')
            if report['study_status'] == 'candidate' and cases_file:
                eval_args = ['learn-evaluate', report['candidate_id'],
                             '--cases-file', str(cases_file.resolve()),
                             '--evaluator', str(evaluator.resolve())]
                for case_id in development_cases:
                    eval_args += ['--development-case', case_id]
                evaluation = _run_mission(home, output, 'evaluation', eval_args, timeout=timeout)
                report['transfer_status'] = 'passed' if evaluation.get('passed') is True else 'failed'
                report['evaluation_receipt_sha256'] = _write_json(output / 'evaluation.json', evaluation)
                report['promotion_ready'] = bool(
                    extraction['local_extraction_gate'] and evaluation.get('passed') is True)
        report['skill_activated'] = bool(list((home / 'skills').glob('nara-learned-*')))
        if report['skill_activated']:
            raise RuntimeError('media live gate unexpectedly activated a learned skill')
        _write_json(output / 'report.json', report)
        return report
    finally:
        reset_nara_home_override(token)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--media', type=Path, required=True)
    parser.add_argument('--modality', choices=('audio', 'video'), required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--language', default='pt')
    parser.add_argument('--transcript', type=Path, help='human supplied transcript; does not count as local STT')
    parser.add_argument('--objective')
    parser.add_argument('--model', help='installed local Ollama model for an inactive study candidate')
    parser.add_argument('--stt-model', help='Whisper model name or local snapshot path; default base')
    parser.add_argument('--cases-file', type=Path)
    parser.add_argument('--evaluator', type=Path)
    parser.add_argument('--development-case', action='append', default=[])
    parser.add_argument('--timeout', type=int, default=180)
    args = parser.parse_args()
    report = run(args.media.resolve(), args.output.resolve(), modality=args.modality,
                 language=args.language, transcript=args.transcript,
                 objective=args.objective, model=args.model, stt_model=args.stt_model, cases_file=args.cases_file,
                 evaluator=args.evaluator, development_cases=tuple(args.development_case),
                 timeout=args.timeout)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['promotion_ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
