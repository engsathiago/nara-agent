"""Opt-in macOS gate: Nara edits one owned TextEdit file and verifies disk bytes."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time

from model_tools import handle_function_call
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.verification import VerificationService
from tools.computer_use.tool import release_computer_use_session, set_approval_callback


MISSION = 'owned-real-textedit-v1'
SESSION = 'owned-real-textedit-session-v1'
CRITERION = 'Nara saves exact bytes in its owned TextEdit document'
INITIAL = 'Nara real app gate: draft\n'
EXPECTED = 'Nara real app gate: verified\n'
TEXTEDIT_BUNDLE = 'com.apple.TextEdit'


def _call(args):
    raw = handle_function_call('computer_use', args, task_id=SESSION, session_id=SESSION)
    value = json.loads(raw) if isinstance(raw, str) else raw
    if not isinstance(value, dict):
        raise ValueError('computer_use returned no object')
    return value


def _window(title):
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        rows = [row for row in _call({'action': 'list_windows'}).get('windows', [])
                if row.get('title') == title and not row.get('off_screen')]
        if len(rows) == 1:
            return rows[0]
        if len(rows) > 1:
            raise ValueError('owned document title is ambiguous')
        time.sleep(.2)
    raise TimeoutError('owned TextEdit window was not visible on the current desktop')


def _textedit_running():
    return subprocess.run(['pgrep', '-x', 'TextEdit'], capture_output=True, check=False, timeout=2).returncode == 0


def _capture(window):
    value = _call({'action': 'capture', 'mode': 'ax', 'pid': window['pid'],
                   'window_id': window['window_id']})
    if value.get('code') == 'capture_unavailable' or value.get('width', 0) <= 0:
        raise ValueError('owned TextEdit capture unavailable')
    if value.get('window_title') != window['title']:
        raise ValueError('TextEdit capture did not identify the owned document')
    return value


def _field(capture, text):
    fields = [row for row in capture.get('elements', [])
              if row.get('role') == 'AXTextArea' and text.strip() in row.get('label', '')]
    if len(fields) != 1:
        raise ValueError('exact owned TextEdit field not observed')
    return fields[0]


def _input(args, observations):
    value = _call(args)
    observations.append({key: value.get(key) for key in ('action', 'ok', 'effect', 'verified', 'verdict')})
    return value


def _edit(window, observations):
    first = _capture(window)
    field = _field(first, INITIAL)
    clicked = _input({'action': 'click', 'element': field['index']}, observations)
    if clicked.get('ok') is not True:
        # A failed semantic click cannot authorize a blind repeat. Re-observe
        # the same document, then use the driver's fallback for that exact field.
        fresh = _capture(window)
        field = _field(fresh, INITIAL)
        point = field.get('coordinate_fallback')
        if not isinstance(point, list) or len(point) != 2:
            raise ValueError('no same-field pixel fallback')
        clicked = _input({'action': 'click', 'coordinate': point}, observations)
    if clicked.get('ok') is not True:
        raise ValueError('owned TextEdit field could not be targeted')
    for args in ({'action': 'key', 'keys': 'cmd+a'}, {'action': 'type', 'text': EXPECTED}):
        if _input(args, observations).get('ok') is not True:
            raise ValueError('owned TextEdit text entry did not complete')
    if _field(_capture(window), EXPECTED).get('role') != 'AXTextArea':
        raise ValueError('owned TextEdit value did not read back')


def _mission(root, title):
    store = MissionStore(root / 'missions.db')
    store.create(Mission(mission_id=MISSION, objective='Edit one owned temporary TextEdit file through Nara',
                         completion_criteria=[CRITERION], runtime_version='real-textedit-gate-v1'),
                 actor_id='fixture', idempotency_key='real-textedit:create')
    store.transition(MISSION, 'planned', idempotency_key='real-textedit:planned')
    store.transition(MISSION, 'running', idempotency_key='real-textedit:running')
    receipts = ReceiptStore(store)
    for receipt_id, intention in (('text-entry', 'enter exact text in owned document'),
                                  ('save-file', 'save exact owned document bytes')):
        receipts.prepare(Receipt(receipt_id=receipt_id, mission_id=MISSION, task_id=receipt_id,
                                 intention=intention, agent_id='nara-real-app-control', tool='computer_use',
                                 target=title, idempotency_key='real-textedit:' + receipt_id))
    return store, receipts


def _verify(root, path, window, observations, store):
    disk = path.read_bytes()
    if disk != EXPECTED.encode():
        raise ValueError('owned TextEdit disk bytes differ from the observed AX text')
    evidence = root / 'evidence.json'
    evidence.write_text(json.dumps({'document': path.name, 'window_id': window['window_id'],
                                    'actions': observations, 'disk_sha256': hashlib.sha256(disk).hexdigest(),
                                    'disk_size': len(disk)}, sort_keys=True, indent=2) + '\n')
    artifacts = ArtifactStore(store, root / 'artifacts')
    artifact = artifacts.put_file(MISSION, evidence, producer_id='independent-disk-verifier',
                                  media_type='application/json')
    VerificationService(store, artifacts).record(Verification(
        verification_id='real-textedit-verify', mission_id=MISSION, criterion=CRITERION,
        verifier_id='independent-disk-verifier', executor_id='nara-real-app-control',
        status=VerificationStatus.PASS, evidence_artifact_ids=[artifact.artifact_id],
        method='read exact owned file bytes outside cua-driver after save',
        explanation='AX text and exact saved bytes match the preregistered expected content'))
    store.transition(MISSION, 'verifying', idempotency_key='real-textedit:verifying')
    mission = store.transition(MISSION, 'completed', idempotency_key='real-textedit:completed')
    return {'status': 'passed', 'mission_status': mission.status.value,
            'artifact_id': artifact.artifact_id, 'disk_sha256': hashlib.sha256(disk).hexdigest(),
            'event_count': len(store.events(MISSION))}


def run(root: Path):
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    profile = root / 'profile'
    profile.mkdir()
    title = 'nara-owned-' + secrets.token_hex(6) + '.txt'
    path = root / title
    path.write_text(INITIAL)
    prior_home = os.environ.get('NARA_HOME')
    os.environ['NARA_HOME'] = str(profile)
    opened = False
    result = {'status': 'blocked', 'gate': 'real TextEdit document through Nara computer_use'}
    try:
        if _textedit_running():
            raise ValueError('TextEdit is already running; this gate requires its own app instance')
        store, receipts = _mission(root, title)
        subprocess.run(['open', '-b', TEXTEDIT_BUNDLE, str(path)], check=True, timeout=10)
        opened = True
        # LaunchServices can open the document on a different Space while leaving
        # our desktop on a fullscreen Space. Activate only the app we launched,
        # then let exact-title discovery confirm the document is visible.
        subprocess.run(['osascript', '-e', f'tell application id "{TEXTEDIT_BUNDLE}" to activate'],
                       check=True, timeout=10)
        window = _window(title)
        observations = []
        set_approval_callback(lambda *_args, **_kwargs: 'once')
        _edit(window, observations)
        receipts.settle(MISSION, 'text-entry', EffectStatus.CONFIRMED,
                        observed_result={'ax_text': EXPECTED}, verification_method='fresh TextEdit AX value',
                        verification_status=VerificationStatus.PASS,
                        idempotency_key='real-textedit:text-confirmed')
        if _input({'action': 'key', 'keys': 'cmd+s'}, observations).get('ok') is not True:
            raise ValueError('TextEdit save key did not reach the owned window')
        if path.read_bytes() != EXPECTED.encode():
            raise ValueError('TextEdit save did not persist exact owned bytes')
        receipts.settle(MISSION, 'save-file', EffectStatus.CONFIRMED,
                        observed_result={'disk_sha256': hashlib.sha256(path.read_bytes()).hexdigest()},
                        verification_method='independent owned file byte read',
                        verification_status=VerificationStatus.PASS,
                        idempotency_key='real-textedit:save-confirmed')
        result.update(_verify(root, path, window, observations, store))
    except (OSError, RuntimeError, ValueError, TimeoutError, subprocess.SubprocessError) as exc:
        result['reason'] = str(exc)
    finally:
        set_approval_callback(None)
        release_computer_use_session(SESSION)
        if opened:
            try:
                closed = subprocess.run(['osascript', '-e', f'tell application id "{TEXTEDIT_BUNDLE}" to quit'],
                                        capture_output=True, timeout=10, check=False)
                deadline = time.monotonic() + 3
                while closed.returncode == 0 and _textedit_running() and time.monotonic() < deadline:
                    time.sleep(.1)
                result['cleanup_status'] = 'confirmed' if closed.returncode == 0 and not _textedit_running() else 'unknown'
            except (OSError, subprocess.TimeoutExpired):
                result['cleanup_status'] = 'unknown'
            if result['cleanup_status'] != 'confirmed' and result['status'] == 'passed':
                result.update(status='blocked', reason='owned TextEdit cleanup unconfirmed')
        if prior_home is None:
            os.environ.pop('NARA_HOME', None)
        else:
            os.environ['NARA_HOME'] = prior_home
    (root / 'result.json').write_text(json.dumps(result, sort_keys=True) + '\n')
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', required=True, type=Path)
    args = parser.parse_args()
    if sys.platform != 'darwin':
        parser.error('real TextEdit gate requires macOS')
    result = run(args.root)
    print(json.dumps(result, sort_keys=True))
    return 0 if result['status'] == 'passed' else 1


if __name__ == '__main__':
    raise SystemExit(main())
