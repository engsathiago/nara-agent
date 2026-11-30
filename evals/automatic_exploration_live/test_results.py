"""Offline classification checks: a local metadata rejection is not transparent."""

from evals.automatic_exploration_live.results import transport_transparent


def test_predeclared_chat_quota_does_not_hide_metadata_or_transport_failure():
    upstream = {'path': '/api/show', 'upstream_forwarded': True, 'status': 200}
    quota = {'path': '/v1/chat/completions', 'experimental_refusal': 'experimental_chat_quota', 'status': 400}
    assert transport_transparent([upstream, quota])
    metadata_rejection = {'path': '/api/v1/models', 'experimental_refusal': 'unsupported_proxy_path', 'status': 400}
    assert not transport_transparent([upstream, quota, metadata_rejection])
    assert not transport_transparent([upstream, {'path': '/v1/chat/completions', 'transport_error': 'TimeoutError'}])
