"""Leader reservations in the same mission counter used by owner-backed workers."""

from __future__ import annotations

import json
import time
import uuid

from agent.request_cost_budget import RequestCostBudgetError, _amount
from decimal import ROUND_FLOOR
from plugins.mission_control.contracts import TERMINAL_MISSION_STATUSES
from plugins.mission_control.store import MissionStore


class LocalMissionBudgetStore:
    def __init__(self, db, session_id: str):
        self.db, self.session_id = db, session_id

    def _mission(self, mission_id, limit, conn=None):
        path = self.db.db_path.parent / "plugin-data" / "mission-control" / "missions.db"
        if not path.is_file():
            raise RequestCostBudgetError("mission budget unavailable")
        mission = MissionStore(path).get(mission_id)
        if (mission is None or mission.status in TERMINAL_MISSION_STATUSES
                or mission.session_id != self.session_id
                or mission.goal_ref.get("session_id") != self.session_id
                or _amount(mission.budget.get("budget_usd"), ROUND_FLOOR) != limit):
            raise RequestCostBudgetError("mission budget unavailable")

    def open_request_cost_budget(self, mission_id, limit_microusd, contracts):
        self._mission(mission_id, limit_microusd)
        encoded = json.dumps(contracts, sort_keys=True, separators=(",", ":"))

        def write(conn):
            conn.execute("INSERT OR IGNORE INTO mission_request_budgets "
                         "(mission_id,limit_microusd,contracts_json) VALUES(?,?,?)",
                         (mission_id, limit_microusd, encoded))
            row = conn.execute("SELECT limit_microusd,contracts_json FROM mission_request_budgets "
                               "WHERE mission_id=?", (mission_id,)).fetchone()
            if tuple(row) != (limit_microusd, encoded):
                raise RequestCostBudgetError("mission budget changed")
            conn.execute("INSERT OR IGNORE INTO mission_request_workers "
                         "(worker_session_id,mission_id,limit_microusd) VALUES(?,?,?)",
                         (self.session_id, mission_id, limit_microusd))
            participant = conn.execute("SELECT mission_id,limit_microusd FROM mission_request_workers "
                                       "WHERE worker_session_id=? AND mission_id=?",
                                       (self.session_id, mission_id)).fetchone()
            if tuple(participant) != (mission_id, limit_microusd):
                raise RequestCostBudgetError("leader budget changed")

        self.db._execute_write(write)

    def reserve_request_cost(self, mission_id, contract_id, ceiling_microusd):
        def write(conn):
            budget = conn.execute("SELECT limit_microusd,contracts_json FROM mission_request_budgets "
                                  "WHERE mission_id=?", (mission_id,)).fetchone()
            if budget is None:
                raise RequestCostBudgetError("mission budget unavailable")
            self._mission(mission_id, budget["limit_microusd"], conn=conn)
            if not any(row["contract_id"] == contract_id and row["ceiling_microusd"] == ceiling_microusd
                       for row in json.loads(budget["contracts_json"])):
                raise RequestCostBudgetError("mission route contract changed")
            if conn.execute("UPDATE mission_request_budgets SET reserved_microusd=reserved_microusd+? "
                            "WHERE mission_id=? AND reserved_microusd<=limit_microusd-?",
                            (ceiling_microusd, mission_id, ceiling_microusd)).rowcount != 1:
                raise RequestCostBudgetError("request_budget_exhausted")
            if conn.execute("UPDATE mission_request_workers SET reserved_microusd=reserved_microusd+? "
                            "WHERE worker_session_id=? AND mission_id=? AND reserved_microusd<=limit_microusd-?",
                            (ceiling_microusd, self.session_id, mission_id, ceiling_microusd)).rowcount != 1:
                raise RequestCostBudgetError("request_budget_exhausted")
            request_id = uuid.uuid4().hex
            conn.execute("INSERT INTO mission_request_reservations "
                         "(request_id,mission_id,worker_session_id,contract_id,ceiling_microusd,admitted_at) "
                         "VALUES(?,?,?,?,?,?)", (request_id, mission_id, self.session_id,
                                               contract_id, ceiling_microusd, time.time()))
            return request_id

        return self.db._execute_write(write)

    def observe_request_cost_response(self, request_id, status_code):
        def write(conn):
            row = conn.execute("SELECT response_status FROM mission_request_reservations "
                               "WHERE request_id=? AND worker_session_id=?",
                               (request_id, self.session_id)).fetchone()
            if row is None or (row["response_status"] is not None and row["response_status"] != status_code):
                raise RequestCostBudgetError("request reservation unavailable")
            conn.execute("UPDATE mission_request_reservations SET response_status=? WHERE request_id=?",
                         (status_code, request_id))

        self.db._execute_write(write)

    def request_cost_budget(self, mission_id):
        with self.db._read_ctx() as conn:
            row = conn.execute("SELECT limit_microusd,reserved_microusd FROM mission_request_workers "
                               "WHERE worker_session_id=? AND mission_id=?",
                               (self.session_id, mission_id)).fetchone()
            if row is None:
                raise RequestCostBudgetError("mission budget unavailable")
            reservations = [dict(item) for item in conn.execute(
                "SELECT * FROM mission_request_reservations WHERE worker_session_id=? AND mission_id=? "
                "ORDER BY admitted_at,request_id", (self.session_id, mission_id)).fetchall()]
        return {"worker_session_id": self.session_id, "limit_microusd": row["limit_microusd"],
                "reserved_microusd": row["reserved_microusd"], "reservations": reservations}


class PreMissionBudgetStore(LocalMissionBudgetStore):
    """A durable input reserves under the eventual mission ID before that mission exists."""

    def __init__(self, db, session_id: str, input_ref: str):
        super().__init__(db, session_id)
        self.input_ref = input_ref

    def _mission(self, mission_id, limit, conn=None):
        from plugins.mission_control.mission_surface import provisional_mission_id

        if mission_id != provisional_mission_id(self.session_id, self.input_ref):
            raise RequestCostBudgetError("provisional mission identity changed")
        path = self.db.db_path.parent / "plugin-data" / "mission-control" / "missions.db"
        if path.is_file() and MissionStore(path).get(mission_id) is not None:
            return super()._mission(mission_id, limit, conn=conn)
        if conn is None:
            with self.db._read_ctx() as reader:
                row = reader.execute("SELECT leader_session_id,input_ref,status FROM mission_request_pending "
                                     "WHERE mission_id=?", (mission_id,)).fetchone()
        else:
            row = conn.execute("SELECT leader_session_id,input_ref,status FROM mission_request_pending "
                               "WHERE mission_id=?", (mission_id,)).fetchone()
        if row is None or tuple(row) != (self.session_id, self.input_ref, "active"):
            raise RequestCostBudgetError("provisional mission budget unavailable")

    def open_request_cost_budget(self, mission_id, limit_microusd, contracts):
        from plugins.mission_control.mission_surface import provisional_mission_id

        if mission_id != provisional_mission_id(self.session_id, self.input_ref):
            raise RequestCostBudgetError("provisional mission identity changed")

        def write(conn):
            conn.execute("INSERT OR IGNORE INTO mission_request_pending "
                         "(mission_id,leader_session_id,input_ref,status) VALUES(?,?,?,'active')",
                         (mission_id, self.session_id, self.input_ref))
            row = conn.execute("SELECT leader_session_id,input_ref,status FROM mission_request_pending "
                               "WHERE mission_id=?", (mission_id,)).fetchone()
            if row is None or tuple(row) != (self.session_id, self.input_ref, "active"):
                raise RequestCostBudgetError("provisional mission budget unavailable")

        self.db._execute_write(write)
        super().open_request_cost_budget(mission_id, limit_microusd, contracts)

    def settle_turn(self, mission_id):
        path = self.db.db_path.parent / "plugin-data" / "mission-control" / "missions.db"
        mission = MissionStore(path).get(mission_id) if path.is_file() else None
        status = "promoted" if mission is not None and mission.session_id == self.session_id \
            and mission.goal_ref.get("session_id") == self.session_id else "abandoned"

        def write(conn):
            conn.execute("UPDATE mission_request_pending SET status=? "
                         "WHERE mission_id=? AND leader_session_id=? AND status='active'",
                         (status, mission_id, self.session_id))

        self.db._execute_write(write)
        return status
