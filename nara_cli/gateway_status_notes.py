"""Notes `nara gateway status` prints beside the running/not-running verdict."""
from __future__ import annotations

from nara_cli.config import get_nara_home


def _incompatible_owner_verdict() -> str | None:
    """``incompatible: <reason>`` when the gateway answering for this home is one this Nara's clients
    (TUI, Desktop, chat) refuse, e.g. an older Nara's daemon left running across an upgrade."""
    from nara_cli.gateway_runtime import discover_gateway_endpoint
    try:
        observed = discover_gateway_endpoint(get_nara_home(), timeout=1.5)
    except (OSError, ValueError):  # discovery reports peers as verdicts; only a bad home lands here
        return None
    if observed.state != "incompatible":
        return None
    return f"incompatible: {observed.reason_code or 'unknown'}"


def report_incompatible_owner(pids) -> bool:
    """Print ✗ (with the fix) when the running gateway cannot serve this Nara; True if printed.
    ``pids`` names the scanned processes for the manual-run line; empty for a service-managed one."""
    stale = _incompatible_owner_verdict()
    if not stale:
        return False
    running = f"Gateway is running (PID: {', '.join(map(str, pids))})" if pids else "The running gateway"
    print(f"✗ {running} but cannot serve this Nara ({stale})")
    print("  It was started by another Nara version; TUI, Desktop and chat cannot attach to it.")
    print("  Replace it with this version:")
    print("    nara gateway restart")
    return True


def report_stale_gateway_code() -> bool:
    """Warn when a live gateway booted before the checkout's current commit.

    A service definition can still match while its Python process retains old
    modules. Compare the control socket's boot identity, not the mutable files
    on disk or a PID alone. Unknown identities cannot establish skew.
    """
    from nara_cli.gateway_runtime import discover_gateway_endpoint
    from nara_cli.version_info import installed_commit_sha

    try:
        observed = discover_gateway_endpoint(get_nara_home(), timeout=1.0)
    except (OSError, ValueError):
        return False
    if observed.state != "ready" or observed.endpoint is None:
        return False
    boot_sha = observed.endpoint.code_sha
    disk_sha = installed_commit_sha()
    if not boot_sha or not disk_sha or boot_sha == disk_sha:
        return False
    print(f"⚠ Gateway uses code {boot_sha[:10]} while this CLI checkout is {disk_sha[:10]}")
    print("  If this checkout owns the gateway, restart it from its owning profile: nara gateway restart")
    return True


def print_standalone_by_config() -> None:
    """Print code-skew and default-profile standalone notes for gateway status."""
    report_stale_gateway_code()
    from nara_cli.profiles import get_active_profile_name, profiles_to_serve
    if (get_active_profile_name() or "default") != "default":
        return
    roster = {name for name, _home in profiles_to_serve(True, include_standalone=True)}
    served = {name for name, _home in profiles_to_serve(True)}
    names = sorted(roster - served - {"default"})
    if names:
        print(f"standalone by config (temporary compatibility shim): {', '.join(names)}")
