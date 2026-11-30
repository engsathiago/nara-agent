"""Conservative request-cost reservations in the session database, before transport I/O."""

import json
import time
import uuid


class SessionRequestCostsMixin:
    def open_request_cost_budget(self, session_id, limit_microusd, contracts):
        encoded = json.dumps(contracts, sort_keys=True, separators=(",", ":"))

        def write(conn):
            conn.execute("INSERT OR IGNORE INTO session_request_budgets "
                         "(session_id, limit_microusd, contracts_json) VALUES (?, ?, ?)",
                         (session_id, limit_microusd, encoded))
            row = conn.execute("SELECT limit_microusd, contracts_json FROM session_request_budgets "
                               "WHERE session_id = ?", (session_id,)).fetchone()
            if tuple(row) != (limit_microusd, encoded):
                raise ValueError("a worker request-cost contract cannot change after admission")
        self._execute_write(write)

    def reserve_request_cost(self, session_id, contract_id, ceiling_microusd):
        request_id = uuid.uuid4().hex

        def write(conn):
            budget = conn.execute("SELECT contracts_json FROM session_request_budgets WHERE session_id = ?",
                                  (session_id,)).fetchone()
            if budget is None or not any(row["contract_id"] == contract_id and row["ceiling_microusd"] == ceiling_microusd
                                         for row in json.loads(budget[0])):
                raise ValueError("worker request-cost contract changed or unavailable")
            changed = conn.execute("UPDATE session_request_budgets SET reserved_microusd = reserved_microusd + ? "
                                   "WHERE session_id = ? AND reserved_microusd <= limit_microusd - ?",
                                   (ceiling_microusd, session_id, ceiling_microusd)).rowcount
            if changed != 1:
                raise ValueError("worker request-cost budget exhausted or unavailable")
            conn.execute("INSERT INTO session_request_reservations "
                         "(request_id, session_id, contract_id, ceiling_microusd, admitted_at) VALUES (?, ?, ?, ?, ?)",
                         (request_id, session_id, contract_id, ceiling_microusd, time.time()))
        self._execute_write(write)
        return request_id

    def observe_request_cost_response(self, request_id, status_code):
        # A response is not billing evidence. The whole admitted ceiling stays consumed.
        self._write_sql("UPDATE session_request_reservations SET response_status = ? WHERE request_id = ?",
                        (status_code, request_id))

    def request_cost_budget(self, session_id):
        rows = self._read_all("SELECT * FROM session_request_budgets WHERE session_id = ?", (session_id,))
        if not rows:
            return None
        budget = dict(rows[0])
        budget["reservations"] = [dict(row) for row in self._read_all(
            "SELECT * FROM session_request_reservations WHERE session_id = ? ORDER BY admitted_at, request_id",
            (session_id,))]
        return budget
