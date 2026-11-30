"""Profile-owned discovery of explicitly configured model routes, without inference."""

import hashlib
import json
import math
import time
from urllib.parse import urlsplit


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()


def _endpoint(value):
    if not value:
        return None
    parsed = urlsplit(value)
    if parsed.scheme not in {'http', 'https'} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('Inventory endpoints must be configured HTTP(S) URLs without embedded credentials or query')
    return value.rstrip('/')


def _credentials(route, profile):
    endpoint = _endpoint(route.get('base_url'))
    key = route.get('api_key')
    if not key and profile is not None and profile.auth_type == 'api_key':
        from nara_cli.auth import resolve_api_key_provider_credentials
        try:
            credentials = resolve_api_key_provider_credentials(route['provider'])
            resolved = _endpoint(credentials.get('base_url'))
            # Never forward another endpoint's credential to a configured override.
            if not endpoint or endpoint == resolved or endpoint == _endpoint(profile.base_url):
                key = credentials.get('api_key')
                endpoint = endpoint or resolved
        except (ValueError, OSError, RuntimeError):
            pass
    return endpoint or (_endpoint(profile.base_url) if profile else None), key


def _probe(route, timeout):
    from providers import get_provider_profile
    profile = get_provider_profile(route['provider'])
    try:
        endpoint, key = _credentials(route, profile)
    except (TypeError, ValueError):
        return {'models': None, 'reachable': None, 'reason': 'endpoint_discovery_unsupported'}, None, None
    method = route.get('catalog', 'provider')
    if method == 'ollama':
        if not endpoint:
            return {'models': None, 'reachable': None, 'reason': 'endpoint_unspecified'}, endpoint, key
        from nara_cli.models_local import _get_ollama_native_headers, probe_ollama_catalog
        return probe_ollama_catalog(endpoint, timeout=timeout,
            headers=_get_ollama_native_headers(endpoint, api_key=key)), endpoint, key
    if profile is None or not profile.supports_model_listing or profile.auth_type not in {'api_key', 'none'}:
        return {'models': None, 'reachable': None, 'reason': 'discovery_unsupported'}, endpoint, key
    try:
        models = profile.fetch_models(api_key=key, base_url=endpoint, timeout=timeout)
    except (ValueError, OSError, RuntimeError):
        models = None
    # Provider catalogs can be partial; absence alone never rejects an otherwise valid route.
    return {'models': models, 'reachable': True if models is not None else None,
            'reason': 'catalog_observed' if models is not None else 'catalog_probe_unknown'}, endpoint, key


def snapshot_configured_routes(routes, *, timeout_seconds=2):
    """Return bounded credential-free observations of supplied configured routes.

    `listed` is membership, `installed` applies only to an explicit Ollama catalog;
    neither implies an executed request. Unsupported or ambiguous probes stay unknown.
    """
    if (not isinstance(routes, list) or not 1 <= len(routes) <= 32 or type(timeout_seconds) not in (int, float)
            or not math.isfinite(timeout_seconds) or not .1 <= timeout_seconds <= 10):
        raise ValueError('Inventory needs 1-32 configured routes and timeout_seconds between .1 and 10')
    rows, probes = [], {}
    deadline = time.monotonic() + 10
    for route in routes:
        if (not isinstance(route, dict) or not all(isinstance(route.get(key), str) and route[key] for key in ('provider', 'model'))
                or route.get('catalog', 'provider') not in {'provider', 'ollama'}):
            raise ValueError('Invalid configured inventory route')
        method = route.get('catalog', 'provider')
        fingerprint = _digest({key: route.get(key) for key in ('provider', 'base_url', 'api_key', 'catalog')})
        if fingerprint not in probes:
            remaining = deadline - time.monotonic()
            probes[fingerprint] = (_probe(route, min(timeout_seconds, remaining)) if remaining > 0 else
                                  ({'models': None, 'reachable': None, 'reason': 'snapshot_budget_exhausted'}, None, None))
        observation, endpoint, key = probes[fingerprint]
        models = observation['models']
        if models is not None and (not isinstance(models, list) or len(models) > 10000 or any(not isinstance(item, str) for item in models)):
            models = None
        listed = route['model'] in models if models is not None else None
        if method == 'ollama' and listed is False and ':' not in route['model']:
            listed = route['model'] + ':latest' in models
        metadata = {'status': 'unknown'}
        remaining = deadline - time.monotonic()
        if method == 'ollama' and listed and endpoint and remaining > 0:
            from nara_cli.models_local import _get_ollama_native_headers, probe_ollama_model_metadata
            metadata = probe_ollama_model_metadata(endpoint, route['model'],
                timeout=min(timeout_seconds, remaining),
                headers=_get_ollama_native_headers(endpoint, api_key=key))
        installed = (False if listed is False or metadata.get('remote') else
                     True if metadata.get('local_architecture') else None) if method == 'ollama' else None
        excluded = observation['reachable'] is False or (method == 'ollama' and listed is False)
        rows.append({'provider': route['provider'], 'model': route['model'], 'configured': True,
            'listed': listed, 'reachable': observation['reachable'], 'installed': installed,
            'metadata': metadata, 'freshness': 'fresh_native_probe' if method == 'ollama' else 'provider_defined_unknown',
            'execution_verified': None, 'catalog': method, 'reason': observation['reason'],
            'eligible': not excluded, 'endpoint_sha256': hashlib.sha256(endpoint.encode()).hexdigest() if endpoint else None,
            'catalog_sha256': _digest(sorted(models)) if models is not None else None,
            'catalog_count': len(models) if models is not None else None})
    snapshot = {'version': 1, 'observed_at': time.time(), 'source': 'configured-provider-catalogs', 'routes': rows}
    return {**snapshot, 'sha256': _digest(snapshot)}
