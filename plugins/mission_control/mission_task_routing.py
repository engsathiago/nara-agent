"""Select from real Kanban workers using their declared roles."""

from dataclasses import dataclass

from nara_cli.config import load_config_readonly
from nara_cli.profiles import get_active_profile_name, list_profiles, normalize_profile_name
from plugins.mission_control.specialists import _select_candidate, _tokens
from plugins.mission_control.store import MissionStoreError


@dataclass(frozen=True)
class RoleMatch:
    name: str
    terms: tuple[str, ...]
    score: float


def _match_profile(profiles, task: str) -> RoleMatch | None:
    query = _tokens(task)
    candidates = []
    for profile in profiles:
        role = _tokens(profile.description)
        overlap = query & role
        if len(overlap) >= 2:
            candidates.append(RoleMatch(profile.name, tuple(sorted(overlap)), len(overlap) / len(role)))
    candidates.sort(key=lambda match: (-match.score, match.name))
    return _select_candidate(candidates, lambda match: match.score)


def select_task_profile(title: str, body: str, requested: str | None) -> dict:
    roster = {profile.name: profile for profile in list_profiles(lazy_skill_count=True)}
    from nara_cli.kanban_db_dispatch import _profile_exists_fn

    # Shared boards can exclude an installed profile from this home's claims.
    can_dispatch = _profile_exists_fn()
    if can_dispatch is None:
        raise MissionStoreError("Kanban worker eligibility could not be verified")
    if requested is not None:
        if not can_dispatch(requested):
            raise MissionStoreError("assignee is not eligible for this Kanban dispatcher")
        return _receipt(roster.get(requested), requested, requested, "explicit_profile",
                        "The tool call named this eligible Kanban profile.")
    eligible = {name: profile for name, profile in roster.items() if can_dispatch(name)}
    match = _match_profile(eligible.values(), f"{title}\n{body}")
    if match:
        terms = ", ".join(match.terms[:8])
        return _receipt(eligible[match.name], match.name, None, "profile_role_match",
                        f"Declared profile role matched task terms: {terms}.")

    kanban = load_config_readonly().get("kanban") or {}
    configured = kanban.get("default_assignee")
    name = normalize_profile_name(configured) if isinstance(configured, str) and configured.strip() else None
    if name in eligible:
        return _receipt(eligible[name], name, None, "configured_default",
                        "No distinct role match. Used the configured Kanban default assignee.")
    name = get_active_profile_name()
    if name in eligible:
        return _receipt(eligible[name], name, None, "active_profile",
                        "No distinct role match or eligible configured default. Used the active profile.")
    raise MissionStoreError("No distinct eligible role match or eligible default profile")


def _receipt(profile, name: str, requested: str | None, basis: str, reason: str) -> dict:
    model = {"provider": profile.provider, "model": profile.model} if profile and profile.model else None
    return {"assignee": name, "requested_assignee": requested, "basis": basis, "reason": reason, "model": model}
