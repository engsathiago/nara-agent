"""Opt-in, operator-attested whole-request ceilings; never infer a price from usage."""

from contextlib import contextmanager
from contextvars import ContextVar
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
import json
import threading
import httpx
from urllib.parse import urlsplit

_CURRENT = ContextVar("request_cost_budget", default=None)
_MICRO = Decimal(1000000)
_MANAGED_GUARD_LOCK = threading.Lock()
_MANAGED_GUARD_COUNT = 0


class RequestCostBudgetError(ValueError):
    pass


def _amount(value, rounding):
    if type(value) not in (int, float):
        raise RequestCostBudgetError("request-cost amounts require finite nonnegative numbers")
    amount = Decimal(str(value))
    if not amount.is_finite() or amount < 0 or amount > Decimal(1000000000):
        raise RequestCostBudgetError("invalid request-cost amount")
    return int((amount * _MICRO).to_integral_value(rounding=rounding))


def _endpoint(value):
    if not isinstance(value, str):
        raise RequestCostBudgetError("request-cost contract requires an exact endpoint")
    parsed = urlsplit(value)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise RequestCostBudgetError("invalid request-cost contract endpoint")
    return value.rstrip("/") + "/chat/completions"


def _contracts(rows):
    if not isinstance(rows, list) or not rows:
        raise RequestCostBudgetError("worker request-cost bound unknown")
    result, identities, ids = [], set(), set()
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"contract_id", "provider", "base_url", "model", "max_request_cost_usd"}:
            raise RequestCostBudgetError("invalid worker whole-request cost contract")
        if row["provider"] != "custom" or any(not isinstance(row[key], str) or not row[key].strip()
                                              for key in ("contract_id", "model")):
            raise RequestCostBudgetError("request-cost contracts currently support explicit custom chat routes")
        endpoint = _endpoint(row["base_url"])
        identity = (endpoint, row["model"])
        if identity in identities or row["contract_id"] in ids:
            raise RequestCostBudgetError("duplicate worker request-cost route")
        identities.add(identity)
        ids.add(row["contract_id"])
        result.append({"contract_id": row["contract_id"], "provider": "custom", "endpoint": endpoint,
                       "model": row["model"], "ceiling_microusd": _amount(row["max_request_cost_usd"], ROUND_CEILING)})
    return result


class RequestCostBudget:
    def __init__(self, store, session_id, limit, contracts):
        from nara_state import SessionDB
        from agent.runtime_session_store import RuntimeSessionStore
        from agent.local_mission_budget import LocalMissionBudgetStore
        if not isinstance(store, (SessionDB, RuntimeSessionStore, LocalMissionBudgetStore)):
            raise RequestCostBudgetError("worker request-cost reservation requires a SessionDB or owner-backed store")
        self.store, self.session_id = store, session_id
        self.contracts = _contracts(contracts)
        self.limit = _amount(limit, ROUND_FLOOR)
        if isinstance(store, SessionDB):
            store.open_request_cost_budget(session_id, self.limit, self.contracts)
        else:
            try:
                store.open_request_cost_budget(session_id, self.limit, self.contracts)
            except Exception as exc:
                raise RequestCostBudgetError("worker request-cost budget unavailable") from exc

    def validate_client(self, provider, base_url, api_mode, model):
        if provider != "custom" or api_mode != "chat_completions" or not any(
            row["endpoint"] == _endpoint(str(base_url)) and row["model"] == model for row in self.contracts
        ):
            raise RequestCostBudgetError("worker route has no whole-request cost contract")

    def request(self, request):
        if request.method != "POST":
            raise RequestCostBudgetError("unsupported request under worker cost contract")
        if not any(row["endpoint"] == str(request.url) for row in self.contracts):
            raise RequestCostBudgetError("outbound route/model has no whole-request cost contract")
        try:
            body = json.loads(request.content)
        except (ValueError, UnicodeError, httpx.RequestNotRead) as exc:
            raise RequestCostBudgetError("unreadable request under worker cost contract") from exc
        model = body.get("model") if isinstance(body, dict) else None
        contract = next((row for row in self.contracts if row["endpoint"] == str(request.url) and row["model"] == model), None)
        if contract is None:
            raise RequestCostBudgetError("outbound route/model has no whole-request cost contract")
        try:
            request.extensions["nara_request_cost_reservation"] = self.store.reserve_request_cost(
                self.session_id, contract["contract_id"], contract["ceiling_microusd"])
        except Exception as exc:
            raise RequestCostBudgetError(str(exc)) from exc

    def response(self, response):
        reservation = response.request.extensions.get("nara_request_cost_reservation")
        if reservation:
            self.store.observe_request_cost_response(reservation, response.status_code)

    def summary(self):
        row = self.store.request_cost_budget(self.session_id)
        return {"scope": "contracted_worker_requests", "worker_session_id": row.get("worker_session_id", self.session_id), "limit_usd": row["limit_microusd"] / 1000000,
                "reserved_ceiling_usd": row["reserved_microusd"] / 1000000,
                "admitted_requests": len(row["reservations"]), "external_invoice_verified": False}


@contextmanager
def cost_budget_scope(budget):
    token = _CURRENT.set(budget)
    try:
        yield
    finally:
        _CURRENT.reset(token)


@contextmanager
def managed_worker_cost_guard():
    """Deny uncontracted LLM calls process-wide, including bare background threads."""
    global _MANAGED_GUARD_COUNT
    with _MANAGED_GUARD_LOCK:
        _MANAGED_GUARD_COUNT += 1
    try:
        yield
    finally:
        with _MANAGED_GUARD_LOCK:
            _MANAGED_GUARD_COUNT -= 1


def _managed_guard_active():
    with _MANAGED_GUARD_LOCK:
        return _MANAGED_GUARD_COUNT > 0


def current_cost_budget(agent=None):
    explicit = getattr(agent, "_request_cost_budget", None)
    budget = explicit if isinstance(explicit, RequestCostBudget) else _CURRENT.get()
    if budget is None and _managed_guard_active():
        raise RequestCostBudgetError("primary inference has no managed worker request-cost contract")
    return budget


def require_contracted_primary_route(agent):
    budget = current_cost_budget(agent)
    if getattr(agent, "_request_cost_budget_unbound", False):
        raise RequestCostBudgetError("mission request-cost transport is not bound")
    if budget is not None and (agent.provider != "custom" or agent.api_mode != "chat_completions"):
        raise RequestCostBudgetError("worker primary route has no whole-request cost contract")


def activate_mission_budget_claim(agent, claim):
    """Bind a mission cost claim to a managed leader before the next model POST."""
    from agent.runtime_session_store import RuntimeSessionStore
    from nara_state import SessionDB
    from agent.local_mission_budget import LocalMissionBudgetStore, PreMissionBudgetStore
    from nara_cli.config import load_config_readonly

    if (not isinstance(claim, dict) or set(claim) not in (
            {"mission_id", "limit_usd"},
            {"mission_id", "limit_usd", "provisional_input_ref"})
            or not isinstance(claim["mission_id"], str) or not claim["mission_id"]):
        raise RequestCostBudgetError("invalid pre-inference cost claim")
    provisional_ref = claim.get("provisional_input_ref")
    if provisional_ref is not None and (not isinstance(provisional_ref, str) or not provisional_ref):
        raise RequestCostBudgetError("invalid provisional input identity")
    store = getattr(agent, "_session_db", None)
    if isinstance(store, SessionDB):
        store = (PreMissionBudgetStore(store, agent.session_id, provisional_ref) if provisional_ref
                 else LocalMissionBudgetStore(store, agent.session_id))
    elif provisional_ref is not None:
        raise RequestCostBudgetError("provisional mission requires a durable local session store")
    elif not isinstance(store, RuntimeSessionStore):
        return  # An ephemeral agent has no durable budget authority.
    existing = getattr(agent, "_request_cost_budget", None)
    if existing is not None:
        if existing.session_id == claim["mission_id"]:
            if existing.limit != _amount(claim["limit_usd"], ROUND_FLOOR):
                raise RequestCostBudgetError("mission request-cost claim changed")
            if isinstance(existing.store, PreMissionBudgetStore) and provisional_ref is None:
                existing.store.settle_turn(existing.session_id)
                agent._request_cost_budget_unbound = True
                setting = load_config_readonly().get("mission_control") or {}
                budget = RequestCostBudget(store, claim["mission_id"], claim["limit_usd"],
                                           setting.get("request_cost_contracts"))
                budget.validate_client(agent.provider, agent.base_url, agent.api_mode, agent.model)
                agent._request_cost_budget = budget
                if not agent._replace_primary_openai_client(reason="mission_budget_promoted"):
                    raise RequestCostBudgetError("mission request-cost transport unavailable")
                agent._close_cached_request_openai_client(reason="mission_budget_promoted")
                agent._request_cost_budget_unbound = False
                _CURRENT.set(budget)
                return
            if getattr(agent, "_request_cost_budget_unbound", False):
                if not agent._replace_primary_openai_client(reason="mission_leader_budget_retry"):
                    raise RequestCostBudgetError("mission request-cost transport unavailable")
                agent._close_cached_request_openai_client(reason="mission_leader_budget_retry")
                agent._request_cost_budget_unbound = False
            _CURRENT.set(existing)
            return
        from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
        from plugins.mission_control.store import MissionStore
        prior = MissionStore.open_default().get(existing.session_id)
        if prior is None or prior.status not in TERMINAL_MISSION_STATUSES:
            raise RequestCostBudgetError("mission request-cost claim changed")
        agent._request_cost_budget = None
        _CURRENT.set(None)
    agent._request_cost_budget_unbound = True
    setting = load_config_readonly().get("mission_control") or {}
    budget = RequestCostBudget(store, claim["mission_id"], claim["limit_usd"],
                               setting.get("request_cost_contracts"))
    budget.validate_client(agent.provider, agent.base_url, agent.api_mode, agent.model)
    agent._request_cost_budget = budget
    if not agent._replace_primary_openai_client(reason="mission_leader_budget"):
        raise RequestCostBudgetError("mission request-cost transport unavailable")
    agent._close_cached_request_openai_client(reason="mission_leader_budget")
    agent._request_cost_budget_unbound = False
    _CURRENT.set(budget)


def settle_provisional_turn(agent):
    """Close a proposal without a mission; retain its spent reservations for audit."""
    from agent.local_mission_budget import PreMissionBudgetStore

    budget = getattr(agent, "_request_cost_budget", None)
    if not isinstance(budget, RequestCostBudget) or not isinstance(budget.store, PreMissionBudgetStore):
        return
    status = budget.store.settle_turn(budget.session_id)
    if status == "promoted":
        activate_mission_budget_claim(agent, {"mission_id": budget.session_id,
                                              "limit_usd": budget.limit / 1000000})
        return
    agent._request_cost_budget_unbound = True
    agent._request_cost_budget = None
    _CURRENT.set(None)
    if not agent._replace_primary_openai_client(reason="mission_budget_abandoned"):
        raise RequestCostBudgetError("mission request-cost transport unavailable")
    agent._close_cached_request_openai_client(reason="mission_budget_abandoned")
    agent._request_cost_budget_unbound = False


def activate_pre_llm_tool_budget(agent, raw_result):
    """Bind a trusted pre-inference tool's claim before its first model POST."""
    if not isinstance(raw_result, str):
        return
    try:
        result = json.loads(raw_result)
    except (ValueError, UnicodeError):
        return
    claim = result.get("_nara_request_cost_budget_v1") if isinstance(result, dict) else None
    if claim is not None:
        activate_mission_budget_claim(agent, claim)


def existing_leader_budget(db, session_id):
    """Reopen a leader's shared mission cap for post-turn auxiliary work."""
    from agent.local_mission_budget import LocalMissionBudgetStore

    from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
    from plugins.mission_control.store import MissionStore

    with db._read_ctx() as conn:
        rows = conn.execute(
            "SELECT w.mission_id,b.limit_microusd,b.contracts_json "
            "FROM mission_request_workers w JOIN mission_request_budgets b USING(mission_id) "
            "WHERE w.worker_session_id=?", (session_id,)).fetchall()
    store = MissionStore(db.db_path.parent / "plugin-data" / "mission-control" / "missions.db")
    active = [row for row in rows if (mission := store.get(row["mission_id"])) is not None
              and mission.status not in TERMINAL_MISSION_STATUSES
              and mission.session_id == session_id and mission.goal_ref.get("session_id") == session_id]
    if len(active) != 1:
        return None
    row = active[0]
    contracts = json.loads(row["contracts_json"])
    source = [{"contract_id": item["contract_id"], "provider": item["provider"],
               "base_url": item["endpoint"].removesuffix("/chat/completions"),
               "model": item["model"], "max_request_cost_usd": item["ceiling_microusd"] / 1000000}
              for item in contracts]
    return RequestCostBudget(LocalMissionBudgetStore(db, session_id), row["mission_id"],
                             row["limit_microusd"] / 1000000, source)


def guard_auxiliary_client(client, model):
    """Reserve an auxiliary Chat Completions request through the worker's owner.

    Only the same exact route and metered HTTP transport used by primary calls
    may execute in a capped worker. Unowned threads and adapter wires still
    fail before a provider sees the request.
    """
    budget = _CURRENT.get()
    if budget is None:
        if _managed_guard_active():
            raise RequestCostBudgetError("auxiliary inference has no worker request-cost contract")
        return
    from openai import OpenAI
    if type(client) is not OpenAI or type(client._client) is not _BudgetHTTPClient:
        raise RequestCostBudgetError("auxiliary inference has no metered worker client")
    if getattr(client, "_nara_primary_cost_budget", None) is not None:
        raise RequestCostBudgetError("auxiliary inference cannot reuse the primary client")
    budget.validate_client("custom", client.base_url, "chat_completions", model)
    existing = getattr(client, "_nara_auxiliary_cost_budget", None)
    if existing is not None and existing is not budget:
        raise RequestCostBudgetError("auxiliary client belongs to another worker budget")
    if existing is None:
        client._client.event_hooks["request"].append(budget.request)
        client._client.event_hooks["response"].append(budget.response)
        client._nara_auxiliary_cost_budget = budget


def request_cost_error(error):
    seen = set()
    while error is not None and id(error) not in seen:
        if isinstance(error, RequestCostBudgetError):
            return error
        seen.add(id(error))
        error = error.__cause__ or error.__context__
    return None


class _BudgetHTTPClient(httpx.Client):
    """One HTTP transport send per hook admission; no opaque retrying transports."""

    def __init__(self, *, verify=True, timeout=None):
        from openai import DEFAULT_TIMEOUT
        super().__init__(transport=httpx.HTTPTransport(verify=verify, retries=0, trust_env=False),
                         trust_env=False, follow_redirects=True,
                         timeout=DEFAULT_TIMEOUT if timeout is None else timeout)


def install_budget_http_client(agent, client_kwargs, verify):
    if current_cost_budget(agent) is None:
        return
    if "http_client" in client_kwargs:
        raise RequestCostBudgetError("custom HTTP clients are unsupported under worker request-cost contracts")
    client_kwargs["http_client"] = _BudgetHTTPClient(verify=verify, timeout=client_kwargs.get("timeout"))


def guard_primary_client(agent, client):
    budget = current_cost_budget(agent)
    if budget is None:
        return
    from openai import OpenAI
    if type(client) is not OpenAI or type(client._client) is not _BudgetHTTPClient:
        raise RequestCostBudgetError("unsupported client under worker request-cost contract")
    budget.validate_client(agent.provider, client.base_url, agent.api_mode, agent.model)
    client._client.event_hooks["request"].append(budget.request)
    client._client.event_hooks["response"].append(budget.response)
    client._nara_primary_cost_budget = budget
