"""Whole-request ceilings are reserved before real HTTP, including SDK retries."""

from concurrent.futures import ThreadPoolExecutor
import asyncio
from types import SimpleNamespace

import httpx
from openai import APIConnectionError, APITimeoutError, OpenAI
import pytest

from agent.request_cost_budget import RequestCostBudget, RequestCostBudgetError, cost_budget_scope, guard_primary_client, install_budget_http_client, managed_worker_cost_guard
from nara_state import SessionDB
from tests.fakes.fake_llm_provider import Error, FakeLLMServer, Hang, Raw, Text


def contract(url):
    return [{"contract_id": "fixture-fixed-cent", "provider": "custom", "base_url": url,
             "model": "budget-model", "max_request_cost_usd": 0.01}]


def client_for(url, budget, **kwargs):
    agent = SimpleNamespace(provider="custom", api_mode="chat_completions", model="budget-model",
                            _request_cost_budget=budget)
    install_budget_http_client(agent, kwargs, True)
    client = OpenAI(base_url=url, api_key="fixture", **kwargs)
    guard_primary_client(agent, client)
    return client


def invoke(client, **kwargs):
    return client.chat.completions.create(model="budget-model", messages=[{"role": "user", "content": "hi"}], **kwargs)


def test_concurrent_http_reservations_survive_reopen_and_do_not_refund_missing_usage(tmp_path):
    with FakeLLMServer(aux=lambda _: Raw('{"choices":[{"index":0,"message":{"role":"assistant","content":"charged one cent"},"finish_reason":"stop"}]}')) as server:
        path = tmp_path / "state.db"
        db = SessionDB(db_path=path)
        budget = RequestCostBudget(db, "worker", .02, contract(server.base_url))
        peer_db = SessionDB(db_path=path)
        peer_budget = RequestCostBudget(peer_db, "worker", .02, contract(server.base_url))
        clients = [client_for(server.base_url, item, max_retries=0) for item in (budget, peer_budget)]
        try:
            def request(index):
                try:
                    invoke(clients[index % 2])
                    return True
                except APIConnectionError:
                    return False
            with ThreadPoolExecutor(max_workers=8) as pool:
                assert sum(pool.map(request, range(8))) == 2
            assert len(server.requests) == 2  # The fixture bills one cent for every received request.
            row = db.request_cost_budget("worker")
            assert row["reserved_microusd"] == row["limit_microusd"] == 20000
            assert [r["response_status"] for r in row["reservations"]] == [200, 200]
        finally:
            for client in clients:
                client.close()
            peer_db.close()
            db.close()
        reopened = SessionDB(db_path=path)
        try:
            old = RequestCostBudget(reopened, "worker", .02, contract(server.base_url))
            with client_for(server.base_url, old, max_retries=0) as client, pytest.raises(APIConnectionError):
                invoke(client)
            assert len(server.requests) == 2
            with pytest.raises(ValueError, match="cannot change"):
                RequestCostBudget(reopened, "worker", .03, contract(server.base_url))
        finally:
            reopened.close()


def test_sdk_retry_consumes_each_request_and_budget_denial_is_not_retryable(tmp_path):
    from agent.error_classifier import FailoverReason, classify_api_error
    with FakeLLMServer(aux=lambda _: Error(500, "charged failure", retry_after=0)) as server:
        db = SessionDB(db_path=tmp_path / "state.db")
        try:
            budget = RequestCostBudget(db, "retry-worker", .02, contract(server.base_url))
            with client_for(server.base_url, budget, max_retries=2) as client, pytest.raises(APIConnectionError) as caught:
                invoke(client)
            assert len(server.requests) == 2
            assert len(db.request_cost_budget("retry-worker")["reservations"]) == 2
            verdict = classify_api_error(caught.value)
            assert verdict.reason == FailoverReason.request_budget
            assert not verdict.retryable and not verdict.should_fallback and not verdict.should_rotate_credential
        finally:
            db.close()


def test_streaming_and_auxiliary_gate_and_changed_wire_route(tmp_path):
    from agent.auxiliary_client import _relay_sync_completion, _relay_sync_stream, _relay_async_completion
    from agent.agent_runtime_helpers import _build_switched_client
    with FakeLLMServer(aux=lambda _: Text("streamed")) as server, FakeLLMServer() as other:
        db = SessionDB(db_path=tmp_path / "state.db")
        try:
            budget = RequestCostBudget(db, "stream-worker", .02, contract(server.base_url))
            with client_for(server.base_url, budget, max_retries=0) as client:
                with invoke(client, stream=True) as stream:
                    assert "".join(c.choices[0].delta.content or "" for c in stream if c.choices) == "streamed"
                for run in (_relay_sync_completion, _relay_sync_stream):
                    with cost_budget_scope(budget), pytest.raises(RequestCostBudgetError, match="auxiliary"):
                        run(client, {"model": "budget-model", "messages": [{"role": "user", "content": "aux"}]})
                with cost_budget_scope(budget), pytest.raises(RequestCostBudgetError, match="auxiliary"):
                    asyncio.run(_relay_async_completion(client, {"model": "budget-model", "messages": []}))
                with pytest.raises(APIConnectionError):
                    client.chat.completions.create(model="uncontracted", messages=[{"role": "user", "content": "other"}])
                client.base_url = other.base_url
                with pytest.raises(APIConnectionError):
                    invoke(client)
                changed = SimpleNamespace(provider="anthropic", api_mode="anthropic_messages",
                                          _request_cost_budget=budget)
                with pytest.raises(RequestCostBudgetError, match="primary route"):
                    _build_switched_client(changed, "anthropic", "fixture", other.base_url,
                                           "anthropic_messages", "anthropic")
            assert len(server.requests) == 1 and not other.requests
            assert budget.summary()["reserved_ceiling_usd"] == .01
        finally:
            db.close()


def test_managed_worker_denies_auxiliary_and_unowned_primary_in_bare_threads():
    from agent.agent_init import _build_client
    from agent.auxiliary_client import _relay_sync_completion

    with FakeLLMServer(aux=lambda _: Text("escaped")) as server, \
            OpenAI(base_url=server.base_url, api_key="fixture", max_retries=0) as client:
        kwargs = {"model": "budget-model", "messages": [{"role": "user", "content": "title"}]}
        unowned = SimpleNamespace(provider="custom", api_mode="chat_completions", model="budget-model")
        # ThreadPoolExecutor does not inherit the parent ContextVar. Both SDK
        # seams still fail before any paid wire attempt in a managed worker.
        with managed_worker_cost_guard(), ThreadPoolExecutor(max_workers=2) as pool:
            auxiliary = pool.submit(_relay_sync_completion, client, kwargs)
            primary = pool.submit(_build_client, unowned, "fixture", server.base_url, None)
            with pytest.raises(RequestCostBudgetError, match="auxiliary"):
                auxiliary.result()
            with pytest.raises(RequestCostBudgetError, match="primary inference"):
                primary.result()
        assert not server.requests


def test_contracted_auxiliary_uses_same_owner_reservation_as_primary(tmp_path):
    from agent.auxiliary_client import _create_openai_client
    from agent.auxiliary_wire import prepare_chat_messages

    with FakeLLMServer(aux=lambda _: Text("goal satisfied")) as server:
        db = SessionDB(db_path=tmp_path / "state.db")
        budget = RequestCostBudget(db, "goal-worker", .02, contract(server.base_url))
        try:
            with managed_worker_cost_guard(), cost_budget_scope(budget):
                with _create_openai_client(api_key="fixture", base_url=server.base_url) as judge:
                    kwargs = {"model": "budget-model", "messages": [{"role": "user", "content": "judge goal"}]}
                    for _ in range(2):
                        prepared = prepare_chat_messages(judge, kwargs)
                        assert judge.chat.completions.create(**prepared).choices[0].message.content == "goal satisfied"
                    with pytest.raises(RequestCostBudgetError):
                        prepare_chat_messages(judge, {**kwargs, "model": "uncontracted"})
                    with pytest.raises(APIConnectionError):
                        judge.chat.completions.create(**prepare_chat_messages(judge, kwargs))
            assert len(server.requests) == 2
            assert budget.summary()["scope"] == "contracted_worker_requests"
            assert budget.summary()["reserved_ceiling_usd"] == .02
        finally:
            db.close()


def test_goal_judge_call_llm_reserves_before_real_http(tmp_path):
    from agent.auxiliary_client import call_llm

    with FakeLLMServer(aux=lambda _: Text('{"verdict":"pass"}')) as server:
        db = SessionDB(db_path=tmp_path / "state.db")
        budget = RequestCostBudget(db, "goal-call", .01, contract(server.base_url))
        kwargs = {"task": "goal_judge", "provider": "custom", "model": "budget-model",
                  "base_url": server.base_url, "api_key": "fixture",
                  "messages": [{"role": "user", "content": "Is goal done?"}]}
        try:
            with managed_worker_cost_guard(), cost_budget_scope(budget):
                result = call_llm(**kwargs)
                assert result.choices[0].message.content == '{"verdict":"pass"}'
                with pytest.raises(Exception) as caught:
                    call_llm(**kwargs)
                from agent.request_cost_budget import request_cost_error
                assert request_cost_error(caught.value) is not None
            assert len(server.requests) == 1
            assert budget.summary()["reserved_ceiling_usd"] == .01
        finally:
            db.close()


def test_redirect_cannot_reuse_the_source_contract(tmp_path):
    seen = []
    def transport(request):
        seen.append(str(request.url))
        return httpx.Response(307, headers={"location": "https://other.invalid/v1/chat/completions"})
    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        budget = RequestCostBudget(db, "redirect-worker", .02, contract("https://contract.invalid/v1"))
        with httpx.Client(transport=httpx.MockTransport(transport), follow_redirects=True,
                          event_hooks={"request": [budget.request], "response": [budget.response]}) as client:
            with pytest.raises(RequestCostBudgetError, match="route/model"):
                client.post("https://contract.invalid/v1/chat/completions", json={"model": "budget-model"})
        assert seen == ["https://contract.invalid/v1/chat/completions"]
        assert budget.summary()["admitted_requests"] == 1
    finally:
        db.close()


def test_custom_http_transport_and_missing_store_are_not_budget_capable(tmp_path):
    with pytest.raises(RequestCostBudgetError, match="SessionDB"):
        RequestCostBudget(None, "worker", .02, contract("https://contract.invalid/v1"))
    db = SessionDB(db_path=tmp_path / "state.db")
    try:
        budget = RequestCostBudget(db, "custom-http", .02, contract("https://contract.invalid/v1"))
        calls = []
        with httpx.Client(transport=httpx.MockTransport(lambda request: calls.append(request))) as transport:
            with pytest.raises(RequestCostBudgetError, match="custom HTTP"):
                client_for("https://contract.invalid/v1", budget, http_client=transport)
            agent = SimpleNamespace(_request_cost_budget=budget)
            with OpenAI(api_key="fixture", http_client=transport) as client:
                with pytest.raises(RequestCostBudgetError, match="unsupported client"):
                    guard_primary_client(agent, client)
        assert not calls
    finally:
        db.close()


def test_lost_response_keeps_full_reservation_before_another_attempt(tmp_path):
    with FakeLLMServer(aux=lambda _: Hang(seconds=.2)) as server:
        db = SessionDB(db_path=tmp_path / "state.db")
        try:
            budget = RequestCostBudget(db, "timeout-worker", .01, contract(server.base_url))
            with client_for(server.base_url, budget, timeout=.05, max_retries=0) as client:
                with pytest.raises(APITimeoutError):
                    invoke(client)
                with pytest.raises(APIConnectionError):
                    invoke(client)
            row = db.request_cost_budget("timeout-worker")
            assert row["reserved_microusd"] == 10000
            assert len(row["reservations"]) == len(server.requests) == 1
            assert row["reservations"][0]["response_status"] is None
        finally:
            db.close()
