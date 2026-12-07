from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from nara_cli import lifecycle, plugins
from nara_state_runtime import RuntimeStoreError
from plugins import mission_control
from plugins.mission_control import cli
from plugins.mission_control.contracts import LeaseStatus, Mission, Receipt
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService, claim_from_kanban


class _Context:
    def __init__(self):
        self.command = None
        self.commands = {}
        self.hooks = {}
        self.tools = {}
        self.auxiliary_tasks = {}

    def get_config(self, key, default=None):
        return default

    def register_auxiliary_task(self, name, **kwargs):
        self.auxiliary_tasks[name] = kwargs

    def register_cli_command(self, **kwargs):
        self.commands[kwargs["name"]] = kwargs
        if kwargs["name"] == "mission":
            self.command = kwargs

    def register_hook(self, name, handler):
        self.hooks[name] = handler

    def register_tool(self, name, **kwargs):
        self.tools[name] = kwargs

    def dispatch_tool(self, name, args):
        raise AssertionError("not used")


def test_plugin_registers_real_mission_cli():
    context = _Context()

    mission_control.register(context)

    assert context.commands["mission"]["setup_fn"] is cli.register_cli
    assert callable(context.commands["mission"]["handler_fn"])
    assert callable(context.commands["trading"]["setup_fn"])
    assert callable(context.commands["trading"]["handler_fn"])
    assert set(context.hooks) == {
        "kanban_task_completed", "kanban_task_blocked", "pre_tool_call", "post_tool_call",
        "pre_kanban_dispatch", "kanban_mission_budget", "kanban_run_admit", "kanban_run_validate",
        "kanban_run_current",
        "kanban_task_claimed", "on_kanban_worker_exited", "on_kanban_worker_stale_claim",
        "on_kanban_dispatch_tick",
        "post_api_request", "pre_api_request", "api_request_error", "subagent_execution",
        "voice_wake_detected", "voice_transcript", "voice_presence", "pre_llm_call",
        "on_gateway_housekeeping", "model_fallback_activated",
    }
    assert callable(context.hooks["on_gateway_housekeeping"])
    assert callable(context.hooks["on_kanban_dispatch_tick"])
    assert callable(context.hooks["api_request_error"])
    assert set(context.tools) == {
        "nara_mission_start", "nara_mission_task_add", "nara_mission_resume", "nara_native_skill_verify", "nara_competence_status", "nara_gap_record", "nara_evolution_status",
        "nara_learning_ingest", "nara_learning_fetch", "nara_learning_claim_propose", "nara_learning_frame_extract",
        "nara_learning_repo_verify", "nara_learning_media_procedure_propose",
        "nara_learning_status",
        "nara_specialist_resolve", "nara_specialist_get",
        "nara_fleet_status",
        "nara_voice_presence",
        "nara_trading_init", "nara_trading_backtest", "nara_trading_status",
        "nara_rea_route", "nara_rea_status",
        "nara_policy_status", "nara_policy_explain", "nara_policy_confirm",
        "nara_policy_stage", "nara_policy_promote", "nara_policy_rollback",
        "nara_privacy_status", "nara_privacy_configure", "nara_privacy_export",
    }


@pytest.mark.parametrize("event,status", [
    ("kanban_task_completed", "done"), ("kanban_task_blocked", "blocked"),
])
def test_terminal_kanban_event_releases_mission_worker_lease(tmp_path, monkeypatch, event, status):
    store = MissionStore(tmp_path / "missions.db")
    store.create(Mission(mission_id="mission-1", objective="build", completion_criteria=["built"]))
    store.request_task("mission-1", "build", {"title": "build"})
    store.link_task("mission-1", "build", "task-1", "running")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    context = _Context()
    mission_control.register(context)
    claim_from_kanban(task_id="task-1", assignee="worker-1", run_id=7, store=store)

    context.hooks[event](task_id="task-1", run_id=7)

    mission = store.get("mission-1")
    assert mission.task_states["task-1"] == status
    assert WorkerLeaseService(store).get("mission-1", "kanban:task-1:7").status is LeaseStatus.RELEASED


def test_capped_mission_budget_reaches_real_hook_registry_and_missing_claim_fails_closed(tmp_path, monkeypatch):
    from gateway.session_kanban import _require_mission_budget_bound

    home = tmp_path / "profile"
    home.mkdir()
    (home / "config.yaml").write_text("{}\n")
    monkeypatch.setenv("NARA_HOME", str(home))
    plugins.discover_plugins(force=True)
    assert lifecycle.has_hook("kanban_mission_budget")
    assert lifecycle.has_hook("api_request_error")

    store = MissionStore.open_default()
    store.create(Mission(mission_id="capped", objective="Complete one card",
                         completion_criteria=["done"], budget={"budget_usd": 0.02}))
    store.transition("capped", "planned")
    store.transition("capped", "running")
    store.request_task("capped", "card", {"board": "default"})
    store.link_task("capped", "card", "task-capped", "running")
    assert lifecycle.invoke_hook("kanban_mission_budget", task_id="task-capped", board="default") == [
        {"mission_id": "capped", "limit_usd": 0.02}
    ]
    with pytest.raises(RuntimeStoreError, match="budget_unavailable"):
        _require_mission_budget_bound("task-capped", None)
    _require_mission_budget_bound("task-capped", {"mission_id": "capped", "limit_usd": 0.02})


def test_gateway_housekeeping_flags_only_preexisting_pending_effects(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    store = MissionStore.open_default()
    receipts = ReceiptStore(store)

    def pending_mission(mission_id):
        store.create(Mission(mission_id=mission_id, objective="write report",
                             completion_criteria=["report verified"]))
        store.transition(mission_id, "planned")
        store.transition(mission_id, "running")
        receipts.prepare(Receipt(receipt_id=f"receipt-{mission_id}", mission_id=mission_id,
                                 task_id=f"task-{mission_id}", intention="write report",
                                 agent_id="worker", tool="write_file", target="report.txt",
                                 idempotency_key=f"write-{mission_id}"))

    pending_mission("before-start")
    context = _Context()
    mission_control.register(context)
    pending_mission("current-process")

    first = context.hooks["on_gateway_housekeeping"]()
    assert first["effect_reconciliation_needed"] == ["before-start"]
    assert store.get("before-start").status.value == "needs_input"
    assert len(store.get("before-start").diagnostics) == 1
    assert store.get("current-process").status.value == "running"
    assert context.hooks["on_gateway_housekeeping"]()["effect_reconciliation_needed"] == []
    assert len(store.get("before-start").diagnostics) == 1


def test_registered_tool_handler_accepts_json_object_and_returns_json(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    context = _Context()
    mission_control.register(context)

    raw = context.tools["nara_policy_status"]["handler"]({})
    status = json.loads(raw)

    assert status["active"]["version_id"] == "default-observe-only-v1"
    assert status["active"]["mode"] == "observe_only"


def test_tool_adapter_maps_payload_fields_and_serializes_result():
    def sample(*, value, suffix="", **context):
        return {"result": f"{value}{suffix}", "session": context["session_id"]}

    handler = mission_control._tool_handler(sample)

    assert json.loads(handler(
        {"value": "nara", "suffix": "-ok"}, session_id="session-1"
    )) == {"result": "nara-ok", "session": "session-1"}


def test_cli_create_and_show_use_durable_store(tmp_path, monkeypatch, capsys):
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    create = SimpleNamespace(
        mission_action="create", mission_id="mission-cli", objective="Build report",
        criteria=["file exists"], session_id="session-1", idempotency_key="create-cli",
    )

    assert cli.mission_command(create) == 0
    created = capsys.readouterr().out
    assert '"mission_id": "mission-cli"' in created

    show = SimpleNamespace(mission_action="show", mission_id="mission-cli", events=True)
    assert cli.mission_command(show) == 0
    output = capsys.readouterr().out
    assert '"event_type": "mission.created"' in output


def test_cli_receipt_and_artifact_surfaces_are_real(tmp_path, monkeypatch, capsys):
    store = MissionStore(tmp_path / "missions.db")
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    store.create(__import__("plugins.mission_control.contracts", fromlist=["Mission"]).Mission(
        mission_id="mission-cli", objective="Build report", completion_criteria=["file exists"],
    ))
    source = tmp_path / "report.txt"
    source.write_text("verified report", encoding="utf-8")

    prepare = SimpleNamespace(
        mission_action="receipt-prepare", mission_id="mission-cli", task_id="task-1",
        intention="write report", agent="worker-1", tool="file.write", target=str(source),
        idempotency_key="write-report", receipt_id="receipt-cli", adapter_version="1",
    )
    assert cli.mission_command(prepare) == 0
    assert '"effect_status": "pending"' in capsys.readouterr().out

    artifact = SimpleNamespace(
        mission_action="artifact-add", mission_id="mission-cli", path=source,
        producer="worker-1", media_type="text/plain", metadata={},
    )
    assert cli.mission_command(artifact) == 0
    output = capsys.readouterr().out
    assert '"artifact_id": "sha256:' in output


def test_worker_ledger_records_each_completed_api_request_once(tmp_path, monkeypatch):
    from agent.turn_response_intake import _fire_post_api_request_hook
    from nara_cli import lifecycle
    from plugins.mission_control.ledger import ExperienceLedger

    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    store = MissionStore.open_default()
    store.create(Mission(mission_id="usage", objective="Count worker usage", completion_criteria=["Usage counted"]))
    store.request_task("usage", "request", {"title": "Work"})
    store.link_task("usage", "request", "task", "running")
    context = _Context()
    mission_control.register(context)
    monkeypatch.setattr(lifecycle, "has_hook", context.hooks.__contains__)
    monkeypatch.setattr(lifecycle, "invoke_hook", lambda name, **kwargs: context.hooks[name](**kwargs))
    monkeypatch.setattr("agent.execution_evidence.request_finished", lambda *args, **kwargs: None)
    monkeypatch.setattr("agent.conversation_loop._moa_reference_metrics_for_hook", lambda agent: None)

    agent = SimpleNamespace(
        session_id="session", platform="cli", model="model", provider="custom",
        base_url="https://provider.invalid", api_mode="chat_completions",
        _api_response_payload_for_hook=lambda *args, **kwargs: {},
        _usage_summary_for_api_request_hook=lambda response: response.usage,
    )
    for request_id, usage in (
        ("turn:api:1", {"input_tokens": 7, "prompt_tokens": 19, "output_tokens": 4}),
        ("turn:api:2", {"input_tokens": 0, "prompt_tokens": 0, "output_tokens": 0}),
        ("turn:api:2", {"input_tokens": 0, "prompt_tokens": 0, "output_tokens": 0}),
        ("turn:api:3", None),
    ):
        _fire_post_api_request_hook(
            agent, SimpleNamespace(usage=usage), SimpleNamespace(content=""), "stop",
            api_messages=[], api_call_count=1, api_duration=0.012, api_start_time=1.0,
            api_request_id=request_id, effective_task_id="task", turn_id="turn",
        )

    ledger = ExperienceLedger.open_default()
    events = ledger.events("usage")
    assert len(events) == 3
    assert {(row["input_tokens"], row["output_tokens"]) for row in events} == {
        (19, 4), (0, 0), (None, None),
    }
    assert all(row["provider"] == "custom" and row["duration_ms"] == 12 for row in events)
    assert ledger.office_task_evidence("usage", "task")["usage"] == {
        "llm_calls": 3, "input_tokens": None, "output_tokens": None,
        "cost_usd": None, "cost_known_usd": None, "unknown_cost_calls": 3,
    }
