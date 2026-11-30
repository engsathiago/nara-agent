"""Separate experiment integrity, incomplete delivery and measured toy-task accuracy."""

import hashlib
import json

from evals.automatic_exploration import run as fixture
from evals.automatic_exploration_live.proxy import CHAT_PATHS


def _responses(records):
    rows = []
    for record in records:
        if record['path'] not in CHAT_PATHS or not record.get('upstream_forwarded'):
            continue
        text = record.get('response', '')
        frames = []
        if text.lstrip().startswith('{'):
            try:
                frames.append(json.loads(text))
            except json.JSONDecodeError:
                frames.append({'incomplete_frame': True})
        else:
            for line in text.splitlines():
                if line.startswith('data: ') and line[6:] != '[DONE]':
                    try:
                        frames.append(json.loads(line[6:]))
                    except json.JSONDecodeError:
                        frames.append({'incomplete_frame': True})
        rows.append({'worker_id': record['worker_id'], 'status': record.get('status'),
                     'transport_error': record.get('transport_error'),
                     'served_models': sorted({frame['model'] for frame in frames if isinstance(frame.get('model'), str)}),
                     'usage': [frame['usage'] for frame in frames if isinstance(frame.get('usage'), dict)],
                     'finish_reasons': [choice.get('finish_reason') for frame in frames for choice in frame.get('choices', [])
                                        if choice.get('finish_reason')],
                     'response_sha256': record.get('response_sha256')})
    return rows


def _workers(report):
    grades = {row['result']['identity']['worker_id']: row['result'] for row in report.get('grades', [])}
    rows = [row for step in report.get('steps', []) for row in step['joined'].get('results', [])]
    rows.extend(report.get('next_mission', {}).get('joined', {}).get('results', []))
    result = []
    for row in rows:
        worker = row.get('worker_id')
        grade = grades.get(worker)
        refused = any(item.get('worker_id') == worker and item.get('experimental_refusal')
                      for item in report['real_http'])
        if refused:
            classification = 'incomplete_experimental_transport_limit'
        elif grade is not None:
            classification = 'completed_correct' if grade['passed'] else 'completed_incorrect_or_format_mismatch'
        else:
            classification = 'incomplete_ungraded_delivery'
        result.append({'worker_id': worker, 'model': row.get('model'), 'status': row.get('status'),
                       'classification': classification, 'score': grade.get('score') if grade else None,
                       'summary': row.get('summary'), 'execution_pair': row.get('execution_pair'),
                       'tool_trace': row.get('tool_trace'), 'api_calls': row.get('api_calls')})
    return result


def _replay(value):
    return (value.get('new_http') == 0 and value.get('new_evaluations') == 0
            and value.get('credit_unchanged') and value.get('events_unchanged')
            and bool(value.get('joined', {}).get('results'))
            and all(row.get('replayed') and row.get('new_api_calls') == 0 for row in value['joined']['results']))


def _rank(row):
    stats = row['performance']
    cost, duration = stats.get('mean_cost_usd'), stats.get('mean_duration_ms')
    # One immutable specialist in this pilot: its equal lexical score cannot decide the tie.
    return (-stats['success_rate'], -stats['mean_score'], cost is None, cost or 0,
            duration is None, duration or 0, row['source'] or '', row['specialist_id'] or '', row['provider'], row['model'])


def _route(report):
    decisions = report.get('decisions', [])
    if not decisions:
        return {'available': False, 'matches_verified_evidence': False}
    next_rows = [row for row in decisions if row['identity']['parent_session_id'] == 'exploration-next-session']
    if not next_rows:
        return {'available': False, 'matches_verified_evidence': False}
    decision = next_rows[0]['joint_decision']
    measured = [row for row in decision['candidates'] if row.get('performance')]
    expected = min(measured, key=_rank) if measured else None
    return {'available': True, 'basis': decision['basis'], 'model': decision['chosen']['model'],
            'expected_from_observed_candidates': expected['model'] if expected else None,
            'matches_verified_evidence': bool(expected and decision['basis'] == 'verified_joint_outcomes'
                                              and decision['chosen']['configuration_key'] == expected['configuration_key']),
            'fallback_without_evidence': not measured and decision['basis'] in ('legacy_fallback', 'capability_filtered_fallback')}


def transport_transparent(records):
    """Only the predeclared chat quota may synthesize a local response in this pilot."""
    return all(not row.get('transport_error') and row.get('experimental_refusal') in (None, 'experimental_chat_quota')
               for row in records)


def classify(report):
    records = report['real_http']
    forwarded = [row for row in records if row['path'] in CHAT_PATHS and row.get('upstream_forwarded')]
    wire = '\n'.join(row['request'] for row in forwarded)
    worker_rows = _workers(report)
    comparisons = [row['result'] for row in report.get('comparisons', [])]
    classification = 'incomplete_no_verified_pair'
    if comparisons:
        delta = comparisons[0]['score_delta']
        classification = 'challenger_win' if delta > 0 else ('tie' if delta == 0 else 'challenger_loss')
    route = _route(report)
    checks = {'transport_transparency': transport_transparent(records),
              'upstream_chat_bound': len(forwarded) <= 12 and report['proxy_admitted_chats'] <= 12,
              'per_worker_chat_bound': all(value <= 2 for value in report['proxy_worker_counts'].values()),
              'sequential_local_execution': report['proxy_fatal'] is None,
              'source_preserved': report['source'] == report['plan']['source'],
              'private_markers_not_forwarded': not any(marker in wire for marker in (fixture.ORACLE_ONLY, fixture.PARENT_ONLY, fixture.HOST_ONLY)),
              'bounded_capture_complete': all(not row.get('response_truncated') for row in records),
              'only_terminal_schema': all([tool['function']['name'] for tool in json.loads(row['request']).get('tools', [])] == ['terminal'] for row in forwarded),
              'replay_no_effects': _replay(report.get('replay', {})),
              'native_restart_no_effects': _replay(report.get('restarted_replay', {})),
              'native_restart_same_environment': report.get('restarted_replay', {}).get('original_environment') == report.get('restarted_replay', {}).get('restored_environment'),
              'cleanup_confirmed': report.get('remaining_owned_containers') == 0,
              'next_route_grounded_or_honest_fallback': route['matches_verified_evidence'] or route.get('fallback_without_evidence', False)}
    refusals = {row.get('worker_id') for row in records if row.get('experimental_refusal')}
    checks['transport_limited_workers_not_scored_as_wrong'] = not any(
        row['worker_id'] in refusals and row['score'] is not None for row in worker_rows)
    return {'experiment_integrity_passed': not report.get('error') and all(checks.values()), 'integrity_checks': checks,
            'pair_outcome': classification, 'worker_classifications': worker_rows, 'next_route': route,
            'observed_responses': _responses(records), 'real_upstream_forwarded_chat_requests': len(forwarded),
            'experimental_refusals': [row for row in records if row.get('experimental_refusal')],
            'request_bodies_sha256': hashlib.sha256(wire.encode()).hexdigest(),
            'interpretation': 'Single declared development pilot; win/tie/loss are observations, not generalized model competence.'}
