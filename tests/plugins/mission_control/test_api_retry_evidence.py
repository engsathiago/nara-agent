"""The runtime's retry-attempt hook reaches the durable Office task detail."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from agent.api_request_hooks import ApiRequestHooksMixin
from agent.turn_api_request import _fire_pre_api_request_hook
from nara_cli import web_server
from nara_cli import lifecycle
from plugins.mission_control import register
from plugins.mission_control.contracts import Mission
from plugins.mission_control.ledger import ExperienceLedger, record_api_retry
from plugins.mission_control.store import MissionStore
from plugins.mission_control.workers import WorkerLeaseService


def test_started_api_retries_survive_reopen_and_reach_office_detail(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path / "profile"))
    store = MissionStore(tmp_path / "missions.db")
    ledger_path = tmp_path / "ledger.db"
    monkeypatch.setattr(MissionStore, "open_default", classmethod(lambda cls: store))
    monkeypatch.setattr(ExperienceLedger, "open_default", classmethod(lambda cls: ExperienceLedger(ledger_path)))
    store.create(Mission(mission_id="retry-mission", objective="Retry provider", completion_criteria=["done"]))
    store.request_task("retry-mission", "request", {"title": "Call model"})
    store.link_task("retry-mission", "request", "task-one", "active")
    WorkerLeaseService(store).claim("retry-mission", "task-one", "worker-one", lease_id="lease-one")

    agent = SimpleNamespace(
        session_id="session-one", platform="desktop", model="model-one", provider="provider-one",
        base_url="http://127.0.0.1", api_mode="chat", tools=[], max_tokens=100,
        _api_request_payload_for_hook=lambda _kwargs: {"secret": "private"},
    )
    hooks = {}

    class Context:
        def register_hook(self, name, callback):
            hooks.setdefault(name, []).append(callback)

        def __getattr__(self, _name):
            return lambda *args, **kwargs: None

    register(Context())
    monkeypatch.setattr(lifecycle, "has_hook", lambda name: name in hooks)
    monkeypatch.setattr(lifecycle, "invoke_hook", lambda name, **payload:
                        [callback(**payload) for callback in hooks.get(name, [])])

    # Exercise the production producer: zero is the first request, then two actual
    # retry-loop entries. Replaying the same hook event cannot double count it.
    for retry_count in (0, 1, 1, 2):
        _fire_pre_api_request_hook(
            agent, {"messages": [{"role": "user", "content": "private"}]}, [], [],
            messages=[], original_user_message="private", approx_tokens=1, total_chars=7,
            retry_count=retry_count, api_call_count=1, api_request_id="turn-one:api:1",
            api_start_time=1.0, effective_task_id="task-one", turn_id="turn-one",
        )
    for failed_retry in (1, 2, 2):
        ApiRequestHooksMixin._invoke_api_request_error_hook(
            agent, task_id="task-one", turn_id="turn-one", api_request_id="turn-one:api:1",
            api_call_count=1, api_start_time=1.0, api_kwargs={}, error_type="ProviderError",
            error_message="private", retry_count=failed_retry, max_retries=3, retryable=True,
        )
    record_api_retry(session_id="other", task_id="missing-task", api_request_id="other:api:1", retry_count=1)

    persisted = ExperienceLedger(ledger_path).events("retry-mission")
    retries = [row for row in persisted if row["kind"] == "llm.retry.started"]
    failures = [row for row in persisted if row["kind"] == "llm.request.failed"]
    assert [row["payload"]["attempt_number"] for row in retries] == [2, 3]
    assert len(failures) == 2
    assert sorted(row["payload"]["attempt_number"] for row in failures) == [2, 3]
    assert all(row["status"] == "failed" and row["cost_usd"] is None for row in failures)
    assert all(row["input_tokens"] is None and row["output_tokens"] is None for row in failures)
    assert all(row["payload"]["delivery"] == "unknown" for row in failures)
    assert all("private" not in str(row) for row in persisted)

    client = TestClient(web_server.app, raise_server_exceptions=False)
    client.headers[web_server._SESSION_HEADER_NAME] = web_server._SESSION_TOKEN
    response = client.get("/api/plugins/mission-control/missions/retry-mission/workers/lease-one")
    assert response.status_code == 200, response.text
    assert response.json()["api_retry_attempts"] == 2
    assert response.json()["api_failed_attempts"] == 2
    assert response.json()["usage"]["llm_calls"] == 0
    assert response.json()["worker_evidence"] is None  # no admitted session
    assert "private" not in response.text


def test_retry_projection_is_scoped_to_admitted_session(tmp_path):
    ledger = ExperienceLedger(tmp_path / "ledger.db")
    for session in ("session-one", "session-two"):
        ledger.record(kind="llm.retry.started", mission_id="mission", task_id="task",
                      session_id=session, status="started")
    ledger.record(kind="tool.completed", mission_id="mission", task_id="task", status="failed")

    assert ledger.office_task_evidence("mission", "task")["api_retry_attempts"] == 2
    assert ledger.office_task_evidence("mission", "task", session_id="session-one")["api_retry_attempts"] == 1
    assert ledger.office_task_evidence("mission", "task")["api_failed_attempts"] == 0
