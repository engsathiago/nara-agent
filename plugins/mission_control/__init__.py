"""Nara Mission Control plugin."""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from functools import wraps
from typing import Any

from plugins.mission_control.contracts import (
    Artifact,
    Mission,
    MissionEvent,
    Receipt,
    Verification,
    WorkerLease,
)

__all__ = ["Artifact", "Mission", "MissionEvent", "Receipt", "Verification", "WorkerLease"]


def _tool_handler(function: Callable[..., Any]) -> Callable[..., str]:
    """Adapt Mission Control's keyword functions to the plugin tool ABI.

    The host dispatches one positional JSON object and requires a textual tool
    result.  Keeping this adapter at the registration boundary lets the domain
    functions retain their convenient keyword API for tests and internal use.
    """

    @wraps(function)
    def handle(args: dict[str, Any] | None = None, **context: Any) -> str:
        payload = dict(args or {})
        result = function(**payload, **context)
        if isinstance(result, str):
            return result
        return json.dumps(result, ensure_ascii=False, sort_keys=True, default=str)

    return handle


def register(ctx) -> None:
    from plugins.mission_control.cli import mission_command, register_cli
    from plugins.mission_control.competence import (
        COMPETENCE_STATUS_SCHEMA,
        GAP_RECORD_SCHEMA,
        competence_status_tool,
        gap_record_tool,
    )
    from plugins.mission_control.consolidation import (
        LEARNING_STATUS_SCHEMA,
        learning_status_tool,
        maybe_run_gateway_consolidation,
    )
    from plugins.mission_control.effect_hooks import post_tool_call, pre_llm_recovered_effect_context
    from plugins.mission_control.specialist_dispatch import pre_tool_call
    from plugins.mission_control.evolution import EVOLUTION_STATUS_SCHEMA, evolution_status_tool
    from plugins.mission_control.dispatch_admission import (
        admit_kanban_dispatch, admit_kanban_run, validate_kanban_run,
        validate_current_kanban_run,
    )
    from plugins.mission_control.file_completion import reconcile_completed_file, reconcile_completed_files
    from plugins.mission_control.fleet import FLEET_STATUS_SCHEMA, fleet_status_tool
    from plugins.mission_control.kanban_bridge import (
        reconcile_created_tasks, reconcile_task_statuses, recover_pending_task_creations,
        sync_task_status,
    )
    from plugins.mission_control.profile_bridge import store_for_task
    from plugins.mission_control.kanban_stop_reconciliation import reconcile_operator_stops
    from plugins.mission_control.ledger import record_api_failure, record_api_retry, record_llm_call, record_model_fallback
    from plugins.mission_control.mission_surface import (
        MISSION_RESUME_SCHEMA, MISSION_START_SCHEMA, pre_llm_mission_context,
        resume_mission_tool, start_mission_tool,
    )
    from plugins.mission_control.mission_task_surface import MISSION_TASK_ADD_SCHEMA, add_mission_task_tool
    from plugins.mission_control.native_skill_outcome import (
        NATIVE_SKILL_VERIFY_SCHEMA, verify_native_skill_tool, verify_ready_outputs,
    )
    from plugins.mission_control.learning_fabric_tool import register_learning_tools
    from plugins.mission_control.policy import (
        POLICY_CONFIRM_SCHEMA,
        POLICY_EXPLAIN_SCHEMA,
        POLICY_PROMOTE_SCHEMA,
        POLICY_ROLLBACK_SCHEMA,
        POLICY_STAGE_SCHEMA,
        POLICY_STATUS_SCHEMA,
        policy_confirm_tool,
        policy_explain_tool,
        policy_promote_tool,
        policy_rollback_tool,
        policy_stage_tool,
        policy_status_tool,
    )
    from plugins.mission_control.privacy import (
        PRIVACY_CONFIGURE_SCHEMA,
        PRIVACY_EXPORT_SCHEMA,
        PRIVACY_STATUS_SCHEMA,
        privacy_configure_tool,
        privacy_export_tool,
        privacy_status_tool,
    )
    from plugins.mission_control.reverse_lab import (
        REA_ROUTE_SCHEMA,
        REA_STATUS_SCHEMA,
        rea_route_tool,
        rea_status_tool,
    )
    from plugins.mission_control.specialists import (
        SPECIALIST_GET_SCHEMA,
        SPECIALIST_RESOLVE_SCHEMA,
        pre_llm_specialist_context,
        specialist_get_tool,
        specialist_resolve_tool,
    )
    from plugins.mission_control.trading_lab import (
        TRADING_BACKTEST_SCHEMA,
        TRADING_INIT_SCHEMA,
        TRADING_STATUS_SCHEMA,
        trading_backtest_tool,
        trading_init_tool,
        trading_status_tool,
    )
    from plugins.mission_control.trading_cli import register_cli as register_trading_cli, trading_command
    from plugins.mission_control.delegate_workers import observe_delegate_worker
    from plugins.mission_control.workers import (
        claim_from_kanban,
        expire_from_kanban,
        reconcile_terminal_leases,
        release_from_kanban,
    )
    from plugins.mission_control.voice_bridge import (
        VOICE_PRESENCE_SCHEMA,
        on_voice_transcript,
        on_voice_wake,
        record_presence,
        voice_presence_tool,
    )

    from plugins.mission_control.study_background import StudyBackground
    from plugins.mission_control.supervisor import MissionSupervisor
    from plugins.mission_control.store import MissionStore

    background_study = StudyBackground(ctx)
    gateway_started_at = datetime.now(UTC)
    attempted_task_recovery: set[tuple[str, str]] = set()

    def on_housekeeping(log=None):
        missions = MissionStore.open_default()
        flagged = MissionSupervisor(missions).flag_preexisting_effects(
            started_at=gateway_started_at)
        recovered_task_links = reconcile_created_tasks(missions)
        recovered_task_creations = recover_pending_task_creations(
            missions, ctx.dispatch_tool, started_at=gateway_started_at,
            attempted=attempted_task_recovery,
        )
        if recovered_task_creations["failed"]:
            (log or logging.getLogger(__name__)).warning(
                "Mission task recovery failed: %s", recovered_task_creations["failed"],
            )
        recovered_task_statuses = reconcile_task_statuses(missions)
        released_terminal_leases = reconcile_terminal_leases(missions)
        reconcile_completed_files(missions)
        native = verify_ready_outputs(missions)
        regression = None
        if any(row["status"] == "fail" for row in native["verified"]):
            from plugins.mission_control.competence import CompetenceRegistry
            from plugins.mission_control.study_checkpoint import StudyBusyError
            from plugins.mission_control.study_jobs import StudyJobs

            try:
                regression = StudyJobs(missions, CompetenceRegistry.open_default(),
                                       ctx.dispatch_tool, ctx.llm).monitor_regressions()
            except StudyBusyError:
                regression = {"status": "busy"}
        consolidation = maybe_run_gateway_consolidation(log)
        return {"effect_reconciliation_needed": flagged, "recovered_task_links": recovered_task_links,
                "recovered_task_creations": recovered_task_creations,
                "recovered_task_statuses": recovered_task_statuses,
                "released_terminal_leases": released_terminal_leases,
                "native_skill_verification": native, "native_skill_regression": regression,
                "consolidation": consolidation, "study": background_study.wake()}

    def handle_cli(args):
        if args.mission_action and args.mission_action.startswith("model-"):
            from plugins.mission_control.model_benchmark_cli import model_command

            return model_command(args, ctx.llm if args.mission_action == "model-benchmark-run" else None)
        llm = ctx.llm if args.mission_action in {"learn-media-study", "study-run", "study-resume", "study-work"} else None
        return mission_command(args, dispatch_tool=ctx.dispatch_tool, llm=llm)

    def on_completed(*, task_id, run_id=None, **kwargs):
        missions = store_for_task(task_id=task_id, board=kwargs.get("board"))
        if missions is None:
            return
        try:
            sync_task_status(task_id=task_id, status="done", run_id=run_id, store=missions)
            mission = missions.mission_for_task(task_id)
            if mission is not None:
                reconcile_completed_file(missions, mission)
        finally:
            release_from_kanban(task_id=task_id, run_id=run_id, store=missions)

    def on_blocked(*, task_id, run_id=None, **kwargs):
        missions = store_for_task(task_id=task_id, board=kwargs.get("board"))
        if missions is None:
            return
        try:
            sync_task_status(task_id=task_id, status="blocked", run_id=run_id, store=missions)
        finally:
            release_from_kanban(task_id=task_id, run_id=run_id, store=missions)

    ctx.register_auxiliary_task(
        "nara_model_benchmark", display_name="Nara model comparison",
        description="Measure configured model routes on frozen inputs with an independent grader.",
        defaults={"timeout": 120},
    )
    ctx.register_auxiliary_task(
        "nara_curriculum", display_name="Nara exercise design",
        description="Generate source-grounded exercises for an independently validated study curriculum",
    )
    ctx.register_auxiliary_task(
        "nara_source_selection", display_name="Nara source comparison",
        description="Compare archived sources with cited reasons before procedural study.",
        defaults={"timeout": 120},
    )
    ctx.register_auxiliary_task(
        "nara_media_study", display_name="Nara media study",
        description="Generate source-quoted inactive procedures from archived learning material.",
        defaults={"timeout": 120},
    )
    ctx.register_cli_command(
        name="mission",
        help="Create and inspect durable Nara missions",
        setup_fn=register_cli,
        handler_fn=handle_cli,
        description="Durable mission event log and reconstructed state.",
    )
    ctx.register_cli_command(
        name="trading",
        help="Inspect and operate optional Trading Labs",
        setup_fn=register_trading_cli,
        handler_fn=trading_command,
        description="Research, backtest, and paper lab controls; live trading unavailable.",
    )
    ctx.register_hook("kanban_task_completed", on_completed)
    ctx.register_hook("kanban_task_blocked", on_blocked)
    ctx.register_hook("on_gateway_housekeeping", on_housekeeping)
    ctx.register_hook("pre_tool_call", pre_tool_call)
    ctx.register_hook("post_tool_call", post_tool_call)
    ctx.register_hook("subagent_execution", observe_delegate_worker)
    ctx.register_hook("pre_kanban_dispatch", admit_kanban_dispatch)
    ctx.register_hook("kanban_run_admit", admit_kanban_run)
    ctx.register_hook("kanban_run_validate", validate_kanban_run)
    ctx.register_hook("kanban_run_current", validate_current_kanban_run)
    from plugins.mission_control.request_budget import mission_budget_for_task
    ctx.register_hook("kanban_mission_budget", mission_budget_for_task)
    ctx.register_hook("kanban_task_claimed", claim_from_kanban)
    ctx.register_hook("on_kanban_worker_exited", release_from_kanban)
    ctx.register_hook("on_kanban_worker_stale_claim", expire_from_kanban)
    ctx.register_hook("on_kanban_dispatch_tick", reconcile_operator_stops)
    ctx.register_hook("post_api_request", record_llm_call)
    ctx.register_hook("pre_api_request", record_api_retry)
    ctx.register_hook("api_request_error", record_api_failure)
    ctx.register_hook("model_fallback_activated", record_model_fallback)
    ctx.register_hook("voice_wake_detected", on_voice_wake)
    ctx.register_hook("voice_transcript", on_voice_transcript)
    ctx.register_hook("voice_presence", record_presence)
    ctx.register_hook("pre_llm_call", pre_llm_specialist_context)
    from plugins.mission_control.request_budget import leader_budget_for_session
    ctx.register_hook("pre_llm_call", leader_budget_for_session)
    ctx.register_hook("pre_llm_call", pre_llm_mission_context)
    ctx.register_hook("pre_llm_call", pre_llm_recovered_effect_context)
    def handle_mission_start(args=None, **context):
        payload = args if isinstance(args, dict) else {}
        result = start_mission_tool(
            payload.get("objective", ""), payload.get("completion_criteria", []),
            session_id=context.get("session_id") or "",
            tool_call_id=context.get("tool_call_id") or "",
            user_task=context.get("user_task"), budget_usd=payload.get("budget_usd"),
            durable_input_ref=context.get("durable_input_ref") or "")
        return json.dumps(result, ensure_ascii=False, sort_keys=True)

    ctx.register_tool(
        name="nara_mission_start", toolset="mission_control",
        schema=MISSION_START_SCHEMA, handler=handle_mission_start, emoji="🚀",
        allow_pre_llm_call=True)
    def handle_mission_task_add(args=None, **context):
        payload = args if isinstance(args, dict) else {}
        result = add_mission_task_tool(
            payload.get("title", ""), payload.get("assignee"), payload.get("body", ""),
            parents=payload.get("parents"), session_id=context.get("session_id") or "",
            tool_call_id=context.get("tool_call_id") or "", user_task=context.get("user_task"),
            dispatch_tool=ctx.dispatch_tool,
            list_worker_profiles=ctx.list_kanban_worker_profiles)
        return json.dumps(result, ensure_ascii=False, sort_keys=True)

    ctx.register_tool(
        name="nara_mission_task_add", toolset="mission_control",
        schema=MISSION_TASK_ADD_SCHEMA, handler=handle_mission_task_add, emoji="📌",
        allow_pre_llm_call=True)
    def handle_mission_resume(args=None, **context):
        payload = args if isinstance(args, dict) else {}
        result = resume_mission_tool(
            payload.get("mission_id", ""), session_id=context.get("session_id") or "")
        return json.dumps(result, ensure_ascii=False, sort_keys=True)

    ctx.register_tool(
        name="nara_mission_resume", toolset="mission_control",
        schema=MISSION_RESUME_SCHEMA, handler=handle_mission_resume, emoji="▶️")
    ctx.register_tool(
        name="nara_native_skill_verify", toolset="mission_control",
        schema=NATIVE_SKILL_VERIFY_SCHEMA, handler=_tool_handler(verify_native_skill_tool), emoji="🔎")
    ctx.register_tool(
        name="nara_competence_status", toolset="mission_control",
        schema=COMPETENCE_STATUS_SCHEMA, handler=_tool_handler(competence_status_tool), emoji="📈")
    ctx.register_tool(
        name="nara_gap_record", toolset="mission_control",
        schema=GAP_RECORD_SCHEMA, handler=_tool_handler(gap_record_tool), emoji="🧩")
    ctx.register_tool(
        name="nara_evolution_status", toolset="mission_control",
        schema=EVOLUTION_STATUS_SCHEMA, handler=_tool_handler(evolution_status_tool), emoji="🧬")
    ctx.register_tool(
        name="nara_learning_status", toolset="mission_control",
        schema=LEARNING_STATUS_SCHEMA, handler=_tool_handler(learning_status_tool), emoji="📖")
    register_learning_tools(ctx, _tool_handler)
    ctx.register_tool(
        name="nara_specialist_resolve", toolset="mission_control",
        schema=SPECIALIST_RESOLVE_SCHEMA, handler=_tool_handler(specialist_resolve_tool), emoji="🧭")
    ctx.register_tool(
        name="nara_specialist_get", toolset="mission_control",
        schema=SPECIALIST_GET_SCHEMA, handler=_tool_handler(specialist_get_tool), emoji="🪖")
    ctx.register_tool(
        name="nara_fleet_status", toolset="mission_control",
        schema=FLEET_STATUS_SCHEMA, handler=_tool_handler(fleet_status_tool), emoji="🖥️")
    ctx.register_tool(
        name="nara_voice_presence", toolset="mission_control",
        schema=VOICE_PRESENCE_SCHEMA, handler=_tool_handler(voice_presence_tool), emoji="🎙️")
    ctx.register_tool(
        name="nara_trading_init", toolset="mission_control",
        schema=TRADING_INIT_SCHEMA, handler=_tool_handler(trading_init_tool), emoji="📊")
    ctx.register_tool(
        name="nara_trading_backtest", toolset="mission_control",
        schema=TRADING_BACKTEST_SCHEMA, handler=_tool_handler(trading_backtest_tool), emoji="🧪")
    ctx.register_tool(
        name="nara_trading_status", toolset="mission_control",
        schema=TRADING_STATUS_SCHEMA, handler=_tool_handler(trading_status_tool), emoji="📉")
    ctx.register_tool(
        name="nara_rea_route", toolset="mission_control",
        schema=REA_ROUTE_SCHEMA, handler=_tool_handler(rea_route_tool), emoji="🔬")
    ctx.register_tool(
        name="nara_rea_status", toolset="mission_control",
        schema=REA_STATUS_SCHEMA, handler=_tool_handler(rea_status_tool), emoji="🧾")
    ctx.register_tool(
        name="nara_policy_status", toolset="mission_control",
        schema=POLICY_STATUS_SCHEMA, handler=_tool_handler(policy_status_tool), emoji="📜")
    ctx.register_tool(
        name="nara_policy_explain", toolset="mission_control",
        schema=POLICY_EXPLAIN_SCHEMA, handler=_tool_handler(policy_explain_tool), emoji="🔎")
    ctx.register_tool(
        name="nara_policy_confirm", toolset="mission_control",
        schema=POLICY_CONFIRM_SCHEMA, handler=_tool_handler(policy_confirm_tool), emoji="✅")
    ctx.register_tool(
        name="nara_policy_stage", toolset="mission_control",
        schema=POLICY_STAGE_SCHEMA, handler=_tool_handler(policy_stage_tool), emoji="📝")
    ctx.register_tool(
        name="nara_policy_promote", toolset="mission_control",
        schema=POLICY_PROMOTE_SCHEMA, handler=_tool_handler(policy_promote_tool), emoji="🚦")
    ctx.register_tool(
        name="nara_policy_rollback", toolset="mission_control",
        schema=POLICY_ROLLBACK_SCHEMA, handler=_tool_handler(policy_rollback_tool), emoji="↩️")
    ctx.register_tool(
        name="nara_privacy_status", toolset="mission_control",
        schema=PRIVACY_STATUS_SCHEMA, handler=_tool_handler(privacy_status_tool), emoji="🔐")
    ctx.register_tool(
        name="nara_privacy_configure", toolset="mission_control",
        schema=PRIVACY_CONFIGURE_SCHEMA, handler=_tool_handler(privacy_configure_tool), emoji="⚙️")
    ctx.register_tool(
        name="nara_privacy_export", toolset="mission_control",
        schema=PRIVACY_EXPORT_SCHEMA, handler=_tool_handler(privacy_export_tool), emoji="📦")

