"""Read the mission's shared request reservations for the Office projection."""

from __future__ import annotations

from contextlib import closing
from decimal import Decimal
import sqlite3

from nara_constants import get_nara_home


def request_cost_projection(declared: dict[str, float]) -> dict[str, dict]:
    """Distinguish an unopened ledger from a failed read; never call reserves billed cost."""
    if not declared:
        return {}
    result = {mission_id: {"state": "not_open"} for mission_id in declared}
    path = get_nara_home() / "state.db"
    if not path.is_file():
        return result
    try:
        with closing(sqlite3.connect(f"{path.as_uri()}?mode=ro", uri=True, timeout=1)) as conn:
            mission_ids = list(declared)
            for offset in range(0, len(mission_ids), 400):
                batch = mission_ids[offset:offset + 400]
                placeholders = ",".join("?" for _ in batch)
                rows = conn.execute(
                    "SELECT mission_id,limit_microusd,reserved_microusd "
                    f"FROM mission_request_budgets WHERE mission_id IN ({placeholders})", batch)
                for mission_id, limit, reserved in rows:
                    expected = int(Decimal(str(declared[mission_id])) * 1000000)
                    if limit != expected or reserved > limit:
                        result[mission_id] = {"state": "mismatch"}
                    else:
                        result[mission_id] = {
                            "state": "available", "reserved_usd": reserved / 1000000,
                            "remaining_usd": (limit - reserved) / 1000000,
                        }
    except (OSError, sqlite3.Error):
        return {mission_id: {"state": "unavailable"} for mission_id in declared}
    return result
