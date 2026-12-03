"""Select from real Kanban workers using their declared roles."""

from dataclasses import dataclass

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
        role = _tokens(profile["description"])
        overlap = query & role
        if len(overlap) >= 2:
            candidates.append(RoleMatch(profile["name"], tuple(sorted(overlap)), len(overlap) / len(role)))
    candidates.sort(key=lambda match: (-match.score, match.name))
    return _select_candidate(candidates, lambda match: match.score)


def select_task_profile(title: str, body: str, requested: str | None, roster: dict) -> dict:
    eligible = {name: profile for name, profile in roster.items() if profile["eligible"]}
    if requested is not None:
        if requested not in eligible:
            raise MissionStoreError("assignee is not eligible for this Kanban dispatcher")
        return _receipt(eligible[requested], requested, "explicit_profile",
                        "The tool call named this eligible Kanban profile.")
    match = _match_profile(eligible.values(), f"{title}\n{body}")
    if match:
        terms = ", ".join(match.terms[:8])
        return _receipt(eligible[match.name], None, "profile_role_match",
                        f"Declared profile role matched task terms: {terms}.")

    default = next((profile for profile in eligible.values() if profile["is_default_assignee"]), None)
    if default is not None:
        return _receipt(default, None, "configured_default",
                        "No distinct role match. Used the configured Kanban default assignee.")
    active = next((profile for profile in eligible.values() if profile["is_active"]), None)
    if active is not None:
        return _receipt(active, None, "active_profile",
                        "No distinct role match or eligible configured default. Used the active profile.")
    raise MissionStoreError("No distinct eligible role match or eligible default profile")


def _receipt(profile: dict, requested: str | None, basis: str, reason: str) -> dict:
    model = {"provider": profile["provider"], "model": profile["model"]} if profile["model"] else None
    return {"assignee": profile["name"], "requested_assignee": requested, "basis": basis,
            "reason": reason, "model": model}
