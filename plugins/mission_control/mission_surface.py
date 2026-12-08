"""Bind an existing mission to the calling session through a plugin tool."""

from __future__ import annotations

import hashlib
import math
import re
from typing import Any

from nara_cli.goals import load_goal
from plugins.mission_control.contracts import Mission, MissionStatus, TERMINAL_MISSION_STATUSES
from plugins.mission_control.file_completion import explicit_file_contract
from plugins.mission_control.goal_bridge import bind_mission_goal
from plugins.mission_control.mission_task_surface import MISSION_TASK_ADD_SCHEMA, direct_report_task_arguments
from plugins.mission_control.store import MissionStore, MissionStoreError


MISSION_RESUME_SCHEMA = {
    "name": "nara_mission_resume",
    "description": (
        "Mission Control status and continuation: resume or continue an existing mission by "
        "mission_id. Retomar ou continuar missão existente pelo ID e consultar seu estado na "
        "sessão atual. The runtime supplies the session identity."
    ),
    "parameters": {
        "type": "object",
        "properties": {"mission_id": {"type": "string"}},
        "required": ["mission_id"],
        "additionalProperties": False,
    },
}

MISSION_START_SCHEMA = {
    "name": "nara_mission_start",
    "description": (
        "Start a durable Nara Mission Control mission for a user-requested multi-step outcome. "
        "Iniciar uma missão persistente a partir da conversa atual, com objetivo e critérios verificáveis. "
        "The runtime supplies session and tool-call identities. Starting is not completing."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "objective": {"type": "string", "minLength": 1, "maxLength": 2000},
            "completion_criteria": {"type": "array", "minItems": 1, "maxItems": 8,
                                    "items": {"type": "string", "minLength": 1, "maxLength": 500}},
            "budget_usd": {"type": "number", "minimum": 0, "maximum": 1000000000,
                           "description": "Optional USD mission cap explicitly supplied by the user; never infer one."},
        },
        "required": ["objective", "completion_criteria"],
        "additionalProperties": False,
    },
}


_CONTINUATION_INTENT = re.compile(
    r"\b(?:continue|continuar|continua|retome|retomar|retoma|prossiga|prosseguir|"
    r"resume|resuming)\b", re.IGNORECASE)
_MISSION_WORD = re.compile(r"\b(?:miss[aã]o|mission)\b", re.IGNORECASE)
_TASK_WORD = re.compile(r"\b(?:tarefa|task)\b", re.IGNORECASE)
_TASK_ACTION = re.compile(
    r"\b(?:adicione|adicionar|inclua|incluir|crie|criar|registre|registrar|add)\b",
    re.IGNORECASE)
_START_INTENT = re.compile(
    r"\b(?:crie|criar|inicie|iniciar|comece|começar|start|create)\b.{0,32}"
    r"\b(?:miss[aã]o|mission)\b", re.IGNORECASE)
_ID_TOKEN = re.compile(r"(?<![\w.-])[\w][\w.:-]{2,127}(?![\w.-])")
_EXPLICIT_BUDGET = re.compile(
    r"\b(?:orçamento máximo|orcamento maximo|teto)(?:\s+de)?\s*:?\s*US\$\s*"
    r"(?P<amount>\d{1,10}(?:[,.]\d{1,6})?)",
    re.IGNORECASE,
)

# Accept only a complete direct request. Longer or more conversational requests may
# express qualifications across sentences, so leave their interpretation to the model.
_DIRECT_START_REQUEST = re.compile(
    r"(?:crie|inicie|comece) uma miss[aã]o para (?P<objective>[^.!?\n]+?)"
    r"(?:\.\s+(?:o critério é que|o critério é|critério:)\s+(?P<criterion>(?:\"[^\"\r\n]+\"|[^\".!?\n])+?))?"
    r"(?:\.\s+orçamento máximo:\s*US\$\s*(?P<budget>\d{1,10}(?:,\d{1,6})?))?"
    r"[.!]?\s*",
    re.IGNORECASE,
)


def _direct_start_scope(user_task: str | None, *, require_criterion: bool = False) -> tuple[str, list[str], float | None] | None:
    if not isinstance(user_task, str):
        return None
    match = _DIRECT_START_REQUEST.fullmatch(user_task.strip())
    if match is None or (require_criterion and not match["criterion"]):
        return None
    objective = match["objective"].strip()
    criterion = (match["criterion"] or "Há evidência verificável da conclusão do objetivo registrado.").strip()
    budget = float(match["budget"].replace(",", ".")) if match["budget"] is not None else None
    return objective, [criterion], budget


def _budget_from_user_task(user_task: str | None) -> float | None:
    if not isinstance(user_task, str):
        return None
    matches = list(_EXPLICIT_BUDGET.finditer(user_task))
    if len(matches) != 1:
        return None
    return float(matches[0]["amount"].replace(",", "."))


def provisional_mission_id(session_id: str, durable_input_ref: str) -> str:
    digest = hashlib.sha256(f"{session_id}\0budgeted:{durable_input_ref}".encode()).hexdigest()[:24]
    return f"chat-{digest}"


def start_mission_tool(objective: str, completion_criteria: list[str], *,
                       session_id: str = "", tool_call_id: str = "",
                       user_task: str | None = None, budget_usd: float | None = None,
                       durable_input_ref: str = "",
                       **_: Any) -> dict[str, Any]:
    """Create and bind a mission from one trusted tool call; replay never creates a second mission."""
    session_id = str(session_id or "").strip()
    tool_call_id = str(tool_call_id or "").strip()
    if not session_id or not tool_call_id or len(session_id) > 256 or len(tool_call_id) > 256:
        return {"status": "refused", "reason": "runtime session_id and tool_call_id are required"}
    source_scope = _direct_start_scope(user_task)
    if source_scope is not None:
        objective, completion_criteria, source_budget = source_scope
        if source_budget is not None:
            if budget_usd is not None and budget_usd != source_budget:
                return {"status": "refused", "reason": "budget_usd differs from the user request"}
            budget_usd = source_budget
    elif (source_budget := _budget_from_user_task(user_task)) is not None:
        if budget_usd is not None and budget_usd != source_budget:
            return {"status": "refused", "reason": "budget_usd differs from the user request"}
        budget_usd = source_budget
    if not isinstance(objective, str) or not 0 < len(objective.strip()) <= 2000:
        return {"status": "refused", "reason": "objective is required and must be at most 2000 characters"}
    if (not isinstance(completion_criteria, list) or not 1 <= len(completion_criteria) <= 8
            or any(not isinstance(item, str) or not 0 < len(item.strip()) <= 500
                   for item in completion_criteria)):
        return {"status": "refused", "reason": "one to eight nonempty completion criteria are required"}
    if budget_usd is not None and (type(budget_usd) not in (int, float)
                                   or not math.isfinite(budget_usd) or not 0 <= budget_usd <= 1000000000):
        return {"status": "refused", "reason": "budget_usd must be a finite nonnegative number"}
    budget = {"budget_usd": budget_usd} if budget_usd is not None else {}
    objective = objective.strip()
    criteria = [item.strip() for item in completion_criteria]
    file_contract = explicit_file_contract(criteria[0]) if source_scope is not None else None
    constraints = {"local_file_completion": file_contract} if file_contract else {}
    identity = hashlib.sha256(f"{session_id}\0{tool_call_id}".encode()).hexdigest()[:24]
    mission_id = (provisional_mission_id(session_id, durable_input_ref)
                  if source_scope is None and source_budget is not None and durable_input_ref
                  and not tool_call_id.startswith("pre-llm:") else f"chat-{identity}")
    store = MissionStore.open_default()
    existing = store.get(mission_id)
    if existing is not None:
        if (existing.session_id != session_id or existing.objective != objective
                or existing.completion_criteria != criteria
                or existing.constraints.get("local_file_completion") != file_contract
                or existing.budget != budget):
            return {"status": "refused", "reason": "tool call already started a different mission",
                    "mission_id": mission_id}
        if existing.status in TERMINAL_MISSION_STATUSES:
            return {"status": existing.status.value, "mission_id": mission_id,
                    "session_id": session_id, "replayed": True}
    else:
        active = next((mission for mission in store.list()
                       if mission.status not in TERMINAL_MISSION_STATUSES
                       and mission.goal_ref.get("session_id") == session_id), None)
        if active is not None:
            return {"status": "refused", "reason": "session already has an active mission",
                    "mission_id": active.mission_id}
        try:
            store.create(Mission(mission_id=mission_id, objective=objective,
                                 completion_criteria=criteria, session_id=session_id,
                                 constraints=constraints, budget=budget),
                         actor_id="mission-leader", idempotency_key=f"chat-start:{tool_call_id}")
        except MissionStoreError:
            # Two invocations of the same call may race. Only the exact stored
            # request may continue; a conflict never creates a second mission.
            existing = store.get(mission_id)
            if (existing is None or existing.session_id != session_id or existing.objective != objective
                    or existing.completion_criteria != criteria
                    or existing.constraints.get("local_file_completion") != file_contract
                    or existing.budget != budget):
                raise
    result = resume_mission_tool(mission_id, session_id=session_id)
    if result.get("status") == "refused":
        current = store.get(mission_id)
        if current is not None and current.status is MissionStatus.DRAFT and not current.goal_ref:
            store.transition(mission_id, MissionStatus.CANCELLED, actor_id="mission-leader",
                             reason=result.get("reason"), idempotency_key="chat-start:bind-refused")
    if source_scope is not None and result.get("status") == "running":
        result.update(objective=objective, completion_criteria=criteria)
    if budget and result.get("status") == "running":
        result["_nara_request_cost_budget_v1"] = {
            "mission_id": mission_id, "limit_usd": budget_usd,
        }
    return {**result, "created_from_chat": True, **budget}


def pre_llm_mission_context(user_message: Any = "", session_id: str = "", *, has_durable_input: bool = False,
                            durable_input_ref: str = "", parent_session_id: str = "",
                            **_: Any) -> dict[str, Any] | None:
    """Admit exact direct requests and guide model-mediated mission requests."""
    text = user_message if isinstance(user_message, str) else ""
    if not session_id or not _MISSION_WORD.search(text):
        return None
    if has_durable_input and not parent_session_id and (scope := _direct_start_scope(text, require_criterion=True)):
        objective, criteria, budget = scope
        arguments = {"objective": objective, "completion_criteria": criteria}
        if budget is not None:
            arguments["budget_usd"] = budget
        return {"tool_call": {"name": MISSION_START_SCHEMA["name"], "arguments": arguments}}
    if _TASK_WORD.search(text) and _TASK_ACTION.search(text):
        store = MissionStore.open_default()
        missions = store.list()
        active = [mission for mission in missions
                  if mission.status is MissionStatus.RUNNING
                  and mission.goal_ref.get("session_id") == session_id]
        if len(active) == 1 and has_durable_input and not parent_session_id:
            if arguments := direct_report_task_arguments(text):
                return {"tool_call": {"name": MISSION_TASK_ADD_SCHEMA["name"], "arguments": arguments}}
        known_ids = {mission.mission_id for mission in missions}
        if len(active) == 1 and not any(
                candidate != active[0].mission_id and candidate in known_ids
                for candidate in _ID_TOKEN.findall(text)):
            return {"context": (
                f"[Nara Mission Control: active mission_id={active[0].mission_id}]\n"
                "To add the requested task to this mission, call nara_mission_task_add through "
                "tool_call with a specific title and body. Omit assignee unless the user named "
                "a profile. Read the tool result before reporting the selected profile or task "
                "status. A linked task has not yet been executed."
            )}
    start_requested = bool(_START_INTENT.search(text))
    if _CONTINUATION_INTENT.search(text) or start_requested:
        store = MissionStore.open_default()
        for candidate in _ID_TOKEN.findall(text):
            mission = store.get(candidate)
            if mission is None or mission.status in TERMINAL_MISSION_STATUSES:
                continue
            bound = str(mission.goal_ref.get("session_id") or "")
            if bound and bound != session_id:
                continue
            return {"context": (
                f"[Nara Mission Control: existing mission_id={candidate}]\n"
                "This mission is stored in Mission Control, independently of the memory provider. "
                "To continue it in this session, call nara_mission_resume through tool_call "
                f"with mission_id={candidate}. Read the tool result before describing its status."
            )}
    if start_requested:
        result = {"context": (
            "[Nara Mission Control: new mission requested]\n"
            "To start a durable mission in this session, call nara_mission_start with the "
            "user's objective and measurable completion_criteria. Preserve requested scope and "
            "do not add subjects, sources or thresholds. Check the result and use any scope it returns."
        )}
        if (budget := _budget_from_user_task(text)) is not None:
            if not has_durable_input or not durable_input_ref or parent_session_id:
                return {"action": "block", "message": "A budgeted mission requires a durable input identity."}
            mission_id = provisional_mission_id(session_id, durable_input_ref)
            if MissionStore.open_default().get(mission_id) is not None:
                return {"context": f"[Nara Mission Control: existing mission_id={mission_id}]"}
            result["request_cost_budget"] = {
                "mission_id": mission_id,
                "limit_usd": budget, "provisional_input_ref": durable_input_ref,
            }
        return result
    return None


def resume_mission_tool(mission_id: str, *, session_id: str = "", **_: Any) -> dict[str, Any]:
    mission_id = str(mission_id or "").strip()
    session_id = str(session_id or "").strip()
    if not mission_id or not session_id:
        return {"status": "refused", "reason": "mission_id and runtime session_id are required"}
    store = MissionStore.open_default()
    mission = store.get(mission_id)
    if mission is None:
        return {"status": "refused", "reason": "mission not found", "mission_id": mission_id}
    bound_session = str(mission.goal_ref.get("session_id") or "")
    if bound_session and bound_session != session_id:
        return {"status": "refused", "reason": "mission belongs to another session",
                "mission_id": mission_id}
    if mission.status in TERMINAL_MISSION_STATUSES:
        return {"status": "refused", "reason": "mission is terminal", "mission_id": mission_id}
    if mission.status is MissionStatus.NEEDS_INPUT:
        return {"status": "needs_input", "reason": "mission requires explicit reconciliation",
                "mission_id": mission_id}
    if mission.status is MissionStatus.PAUSED:
        return {"status": "paused", "reason": "mission was paused by the operator; resume it in Nara Office",
                "mission_id": mission_id}

    try:
        bind_mission_goal(store, mission_id, session_id)
    except MissionStoreError as exc:
        return {"status": "refused", "reason": str(exc), "mission_id": mission_id}
    persisted_goal = load_goal(session_id)
    if persisted_goal is None or persisted_goal.goal != mission.objective:
        return {"status": "goal_unavailable", "reason": "session goal did not persist",
                "mission_id": mission_id, "session_id": session_id}
    if mission.status is MissionStatus.DRAFT:
        mission = store.transition(mission_id, MissionStatus.PLANNED, actor_id="mission-leader",
                                   idempotency_key=f"surface:{session_id}:planned")
    if mission.status in {MissionStatus.PLANNED, MissionStatus.WAITING}:
        mission = store.transition(mission_id, MissionStatus.RUNNING, actor_id="mission-leader",
                                   idempotency_key=f"surface:{session_id}:running")
    return {"status": mission.status.value, "mission_id": mission_id,
            "session_id": session_id, "version": mission.version,
            "event_count": len(store.events(mission_id))}
