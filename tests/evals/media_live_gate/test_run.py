"""Real media decode and a transfer receipt cannot hide missing local extraction."""

import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import wave

import pytest

from evals.media_live_gate.run import extract_evidence, run
from plugins.mission_control.learning_fabric import LearningFabric


def _audio(path: Path) -> None:
    with wave.open(str(path), 'wb') as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        wav.writeframes(b'\0\0' * 16000)


@pytest.mark.skipif(not shutil.which('ffmpeg') or not shutil.which('ffprobe'),
                    reason='ffmpeg and ffprobe unavailable')
def test_video_screen_evidence_does_not_impersonate_local_speech(tmp_path, monkeypatch):
    video = tmp_path / 'lesson.mp4'
    subprocess.run(['ffmpeg', '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
                    '-f', 'lavfi', '-i', 'color=c=white:s=320x180:r=2:d=1',
                    '-c:v', 'mpeg4', str(video)], check=True, capture_output=True, timeout=20)
    transcript = tmp_path / 'transcript.txt'
    transcript.write_text('Este vídeo cita um projeto na tela.', encoding='utf-8')
    monkeypatch.setattr('plugins.mission_control.learning_video_ocr._ocr_backend',
                        lambda frames: ('fixture_ocr', [{'path': str(frame),
                            'text': 'github.com/example/project', 'confidence': 1.0}
                            for frame in frames]))
    fabric = LearningFabric(tmp_path / 'fabric')
    receipt = extract_evidence(fabric, video, modality='video', language='pt', transcript=transcript)
    assert receipt['source_hash'] == hashlib.sha256(video.read_bytes()).hexdigest()
    assert receipt['frame_ocr_status'] == 'complete'
    assert receipt['frame_evidence_count'] == 1
    assert receipt['extraction_status'] == 'transcript_supplied'
    assert receipt['speech_error'] is None
    assert receipt['local_extraction_gate'] is False
    assert fabric.source(receipt['source_id'])['metadata']['frame_ocr']['evidence'][0]['seconds'] == 0


def test_passed_transfer_still_cannot_promote_supplied_transcript(tmp_path, monkeypatch):
    media = tmp_path / 'lesson.wav'
    _audio(media)
    transcript = tmp_path / 'transcript.txt'
    transcript.write_text('Procedimento demonstrado.', encoding='utf-8')
    cases = tmp_path / 'cases.json'
    cases.write_text(json.dumps({'cases': [{'case_id': 'development'}, {'case_id': 'reserved'}]}))
    evaluator = tmp_path / 'eval.py'
    evaluator.write_text('pass\n')
    calls = []

    def mission(_home, _output, label, _args, *, timeout):
        calls.append((label, timeout))
        if label == 'study':
            return {'status': 'candidate', 'candidate': {'candidate_id': 'candidate:one'},
                    'evidence': {'sha256': 'a' * 64}}
        return {'passed': True, 'cases': []}

    monkeypatch.setattr('evals.media_live_gate.run._run_mission', mission)
    output = tmp_path / 'output'
    report = run(media, output, modality='audio', transcript=transcript,
                 objective='Aprender procedimento', model='local-model',
                 cases_file=cases, evaluator=evaluator, development_cases=('development',))
    assert calls == [('study', 180), ('evaluation', 180)]
    assert report['transfer_status'] == 'passed'
    assert report['promotion_ready'] is False
    assert report['skill_activated'] is False
    assert json.loads((output / 'report.json').read_text())['promotion_ready'] is False
