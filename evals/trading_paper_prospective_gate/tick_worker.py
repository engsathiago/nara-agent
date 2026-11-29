"""Consume one pre-registered synthetic tick in an isolated paper lab process."""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import sys

from plugins.mission_control.trading_lab import TradingLab


def process_tick(database: Path, payload: dict) -> dict:
    tick = payload["tick"]
    schedule = payload["session"]
    strategy = payload["strategy"]
    timestamp = datetime.fromisoformat(tick["timestamp"])
    if timestamp.tzinfo != UTC:
        raise ValueError("paper tick timestamp must be UTC")
    current = timestamp.strftime("%H:%M")
    result = {"timestamp": tick["timestamp"], "price": tick["close"],
              "decision": "no_signal"}
    if not schedule["open"] <= current < schedule["close"]:
        result["decision"] = "outside_session"
        return result
    if tick["close"] > strategy["buy_at_or_below"]:
        return result
    engine = TradingLab(database)
    if engine.positions(payload["lab_id"])[0]["quantity"] > 0:
        return result
    key = hashlib.sha256(
        f"{payload['feed_sha256']}:{tick['timestamp']}:buy".encode()).hexdigest()
    try:
        order = engine.paper_order(
            payload["lab_id"], tick["asset"], "buy", strategy["quantity"], tick["close"],
            idempotency_key=key, fee_bps=strategy["fee_bps"],
            slippage_bps=strategy["slippage_bps"],
        )
    except ValueError as exc:
        if "exceeds max_order_notional" not in str(exc):
            raise
        result["decision"] = "risk_blocked"
        return result
    result.update(decision="paper_filled", order_id=order["order_id"],
                  idempotency_key=key)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    args = parser.parse_args()
    result = process_tick(args.database, json.load(sys.stdin))
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
