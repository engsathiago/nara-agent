"""Freeze live configured-route observations at native delegation preparation."""

from dataclasses import replace
import math

from agent.model_inventory import snapshot_configured_routes
from plugins.mission_control.specialist_bindings import canonical, digest


def inventory_settings(config):
    if config.get('backend') != 'nara-measured':
        return None
    settings = ((config.get('backends') or {}).get('nara-measured') or {})
    value = settings.get('inventory')
    if value is None:
        return None
    if (not isinstance(value, dict) or set(value) != {'version', 'timeout_seconds'}
            or type(value['version']) is not int or value['version'] != 1
            or type(value['timeout_seconds']) not in (int, float) or not math.isfinite(value['timeout_seconds'])
            or not .1 <= value['timeout_seconds'] <= 10):
        raise ValueError('inventory requires version 1 and timeout_seconds between .1 and 10')
    return value


def capture_inventory(config):
    policy = inventory_settings(config)
    if policy is None:
        return None
    from plugins.mission_control.measured_delegation import _pool
    settings = config['backends']['nara-measured']
    _pool(settings)  # Validate every configured route before any discovery.
    snapshot = snapshot_configured_routes(settings['routes'], timeout_seconds=policy['timeout_seconds'])
    return {**snapshot, 'configuration_sha256': digest(canonical(config))}


def inventory_pool(candidates, routes, snapshot, *, local_only=False):
    if snapshot is None:
        return candidates, routes
    indexed = {(row['provider'], row['model']): row for row in snapshot['routes']}
    accepted = []
    for candidate in candidates:
        row = indexed[(candidate.provider, candidate.model)]
        if row['eligible'] and (not local_only or
                (row.get('installed') is True and row.get('metadata', {}).get('remote') is False)):
            declared = row.get('metadata', {}).get('capabilities') or {}
            overrides = {key: value for key, value in declared.items() if value is not None}
            accepted.append(replace(candidate, **overrides))
    keys = {(row.provider, row.model) for row in accepted}
    return accepted, {key: route for key, route in routes.items() if key in keys}


def inventory_exclusions(snapshot):
    return [{'provider': row['provider'], 'model': row['model'], 'reason': 'inventory_route_unavailable',
             'inventory_reason': row['reason'], 'listed': row['listed'], 'reachable': row['reachable']}
            for row in (snapshot or {}).get('routes', []) if not row['eligible']]


def validate_inventory_config(snapshot, config):
    if inventory_settings(config) is None:
        if snapshot is not None:
            raise ValueError('Inventory configuration changed during discovery')
    elif snapshot is None or snapshot.get('configuration_sha256') != digest(canonical(config)):
        raise ValueError('Inventory configuration changed or was not prepared by the host')


def inventory_status():
    """Inspect the same configured discovery pipeline without creating a binding."""
    from nara_cli.config import load_config_readonly
    config = (load_config_readonly() or {}).get('delegation') or {}
    if config.get('backend') != 'nara-measured' or inventory_settings(config) is None:
        return {'status': 'disabled', 'message': 'Enable delegation.backend: nara-measured and '
                'delegation.backends.nara-measured.inventory: {version: 1, timeout_seconds: 2} in config.yaml'}
    return {'status': 'observed', 'snapshot': capture_inventory(config)}
