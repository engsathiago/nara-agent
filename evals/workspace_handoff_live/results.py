"""Separate transport/completion evidence from task quality; no learned-allocation inference."""

import json

from evals.workspace_handoff.fixtures import FILE_TOOLS, HOST_ONLY, PARENT_ONLY


def classify(report, plan):
    rows = report.get('http', [])
    chats = [row for row in rows if row['path'].endswith('/chat/completions')]
    requests = []
    for row in chats:
        try:
            requests.append(json.loads(row['request']))
        except (ValueError, KeyError):
            requests.append({})
    observed = {row.get('model') for row in requests}
    expected = {row['model'] for row in plan['models']}
    private_leaked = any(marker in row.get('request', '') for row in rows
                         for marker in (plan['private_marker'], PARENT_ONLY, HOST_ONLY))
    profiles = {frozenset(tool['function']['name'] for tool in row.get('tools', [])) for row in requests}
    deliveries = [step.get('delivery', {}) for step in report.get('steps', [])]
    proofs = report.get('proofs', [])
    attempts = [attempt for hook in report.get('execution_hooks', []) if hook.get('phase') == 'stop'
                for attempt in (hook.get('execution') or {}).get('route', {}).get('attempts', [])]
    response_models = {row.get('response_model') for row in attempts if row.get('status') == 'response'}
    checks = {
        'source_preserved': report.get('source_before') == plan['source'] == report.get('source_after'),
        'metadata_preserved': report.get('models_before') == plan['models'],
        'three_distinct_requested_models': observed == expected,
        'three_models_in_native_responses': response_models == expected,
        'three_tool_profiles': {frozenset(FILE_TOOLS), frozenset({'terminal'}), frozenset(FILE_TOOLS | {'terminal'})} <= profiles,
        'private_context_not_forwarded': not private_leaked,
        'complete_capture': bool(chats) and all(not row.get('request_truncated') and not row.get('response_truncated') for row in rows),
        'transport_complete': bool(chats) and all(not row.get('transport_error') and row.get('status') == 200 for row in chats),
        'three_completed_deliveries': len(deliveries) == 3 and all(row.get('status') == 'completed' for row in deliveries),
        'three_independent_grades': len(proofs) == 3,
        'owned_containers_absent': report.get('remaining_containers') == 0,
    }
    scores = [row['result']['score'] for row in proofs]
    complete = all(checks.values()) and not report.get('error')
    return {'status': 'completed_observation' if complete else 'inconclusive', 'checks': checks,
        'chat_requests': len(chats), 'observed_models': sorted(str(model) for model in observed),
        'metadata_statuses': [{'path': row['path'], 'status': row.get('status'), 'transport_error': row.get('transport_error')}
                              for row in rows if row not in chats],
        'native_attempts': attempts, 'response_models': sorted(str(model) for model in response_models),
        'served_identity_scope': 'server-reported model IDs plus local manifest weights; not independent hardware attestation',
        'graded_count': len(scores), 'scores': scores, 'quality_all_passed': complete and all(score == 1 for score in scores),
        'cost_status': 'unknown', 'learned_allocation_claimed': False,
        'note': 'Transport/timeout/incomplete artifacts are not a model-quality score. Zero measured quality remains a valid observation.'}
