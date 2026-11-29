"""Pre-registered synthetic paper-feed replay; never claims future market proof."""

from __future__ import annotations

import argparse
import csv
from datetime import UTC, datetime
import hashlib
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from typing import Any

from plugins.mission_control.trading_lab import TradingLab


HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _feed_rows(path: Path, protocol: dict) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as stream:
        reader = csv.DictReader(stream)
        if reader.fieldnames != ["timestamp", "asset", "close"]:
            raise ValueError("feed header differs from frozen schema")
        rows = list(reader)
    if len(rows) != len(protocol["expected_decisions"]):
        raise ValueError("feed length differs from pre-registered case count")
    previous = None
    for row in rows:
        timestamp = datetime.fromisoformat(row["timestamp"])
        if (timestamp.tzinfo != UTC or previous is not None and timestamp <= previous
                or row["asset"] != protocol["lab"]["asset"]):
            raise ValueError("feed timestamps or assets differ from frozen protocol")
        previous = timestamp
        row["close"] = float(row["close"])
        if not math.isfinite(row["close"]) or row["close"] <= 0:
            raise ValueError("feed prices must be finite and positive")
    if (rows[0]["timestamp"] != protocol["feed_first_timestamp"]
            or rows[-1]["timestamp"] != protocol["feed_last_timestamp"]):
        raise ValueError("feed period differs from pre-registered timestamps")
    return rows


def _tick_worker(output: Path, payload: dict) -> dict:
    environment = os.environ.copy()
    environment["NARA_HOME"] = str(output / "profile")
    completed = subprocess.run(
        [sys.executable, "-m", "evals.trading_paper_prospective_gate.tick_worker",
         "--database", str(output / "trading.db")],
        input=json.dumps(payload), capture_output=True, text=True,
        cwd=REPO, env=environment, timeout=20, check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"paper tick worker exited {completed.returncode}: {completed.stderr[-400:]}")
    response = json.loads(completed.stdout)
    if not isinstance(response, dict) or response.get("timestamp") != payload["tick"]["timestamp"]:
        raise ValueError("paper tick worker returned an invalid receipt")
    return response


def _audit_ledger(db: Path, protocol: dict) -> dict:
    with sqlite3.connect(db) as conn:
        orders = conn.execute(
            "SELECT asset, side, quantity, requested_price, fill_price, fees, notional "
            "FROM trading_paper_orders ORDER BY created_at",
        ).fetchall()
        account = conn.execute("SELECT cash FROM trading_accounts").fetchone()
        position = conn.execute("SELECT quantity FROM trading_positions WHERE asset = 'BTC'").fetchone()
    if len(orders) != protocol["expected_order_count"] or account is None or position is None:
        raise ValueError("paper ledger order, account, or position count differs from protocol")
    order = orders[0]
    expected_price = 80.0
    expected_fill = expected_price * (1 + protocol["strategy"]["slippage_bps"] / 10000)
    expected_fee = expected_fill * protocol["strategy"]["fee_bps"] / 10000
    expected_cash = protocol["lab"]["starting_cash"] - expected_fill - expected_fee
    if (order[0:4] != ("BTC", "buy", 1.0, expected_price)
            or not math.isclose(order[4], expected_fill, abs_tol=1e-9)
            or not math.isclose(order[5], expected_fee, abs_tol=1e-9)
            or not math.isclose(order[6], expected_fill, abs_tol=1e-9)
            or not math.isclose(position[0], 1.0, abs_tol=1e-9)
            or not math.isclose(account[0], expected_cash, abs_tol=1e-9)):
        raise ValueError("paper ledger fill, holdings, or cash failed independent audit")
    return {"order_count": len(orders), "quantity": position[0], "cash": account[0]}


def run_gate(output: Path, *, protocol_path: Path = HERE / "protocol.json",
             feed_path: Path = HERE / "synthetic_feed.csv") -> dict[str, Any]:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {
        "schema_version": 1, "status": "blocked", "source": "synthetic_fixture",
        "clock": "virtual_replay_utc", "future_period_proven": False,
        "real_broker_adapter_used": False, "real_order_sent": False,
    }
    try:
        protocol_bytes = protocol_path.read_bytes()
        feed_bytes = feed_path.read_bytes()
        protocol = json.loads(protocol_bytes)
        feed_hash = _sha256(feed_bytes)
        if (protocol.get("schema_version") != 1
                or protocol.get("source") != "synthetic_fixture"
                or protocol.get("clock") != "virtual_replay_utc"
                or protocol.get("real_broker_adapter") is not False
                or protocol.get("future_period_claim") is not False
                or protocol.get("feed_sha256") != feed_hash):
            raise ValueError("pre-registered protocol or feed hash differs from frozen fixture")
        rows = _feed_rows(feed_path, protocol)
        sealed = output / "sealed-protocol.json"
        sealed.write_bytes(protocol_bytes)
        result["protocol_sha256"] = _sha256(sealed.read_bytes())
        result["feed_sha256"] = feed_hash
        lab = protocol["lab"]
        strategy = protocol["strategy"]
        engine = TradingLab(output / "trading.db")
        engine.create_lab("Prospective mechanism fixture", [lab["asset"]],
                          benchmark=lab["asset"], mode="paper", lab_id=lab["lab_id"],
                          starting_cash=lab["starting_cash"],
                          limits={"max_order_notional": lab["max_order_notional"],
                                  "max_position_notional": lab["max_position_notional"]})
        # Keep future ticks out of the worker-visible trading database.
        if engine.status()["live_available"] is not False:
            raise RuntimeError("paper live-mode boundary changed")
        receipts = []
        for index, row in enumerate(rows):
            payload = {"tick": row, "session": protocol["session"],
                       "strategy": strategy, "lab_id": lab["lab_id"],
                       "feed_sha256": feed_hash}
            response = _tick_worker(output, payload)
            response["paper_order_count_after"] = engine.status()["paper_order_count"]
            (output / f"tick-{index:02d}.json").write_text(
                json.dumps(response, indent=2, sort_keys=True) + "\n", encoding="utf-8")
            receipts.append(response)
        decisions = [item["decision"] for item in receipts]
        if decisions != protocol["expected_decisions"]:
            raise ValueError("paper decisions differ from pre-registered expected decisions")
        filled = next(item for item in receipts if item["decision"] == "paper_filled")
        replay_payload = {"tick": next(row for row in rows if row["timestamp"] == filled["timestamp"]),
                          "session": protocol["session"], "strategy": strategy,
                          "lab_id": lab["lab_id"], "feed_sha256": feed_hash}
        count_before_replay = engine.status()["paper_order_count"]
        replay = _tick_worker(output, replay_payload)
        count_after_replay = engine.status()["paper_order_count"]
        audit = _audit_ledger(output / "trading.db", protocol)
        if count_after_replay != count_before_replay:
            raise ValueError("replayed tick duplicated a paper fill")
        if _sha256(feed_path.read_bytes()) != feed_hash:
            raise ValueError("feed changed during the replay")
        result.update(status="mechanism_passed", decisions=decisions,
                      tick_count=len(rows), in_session_tick_count=2,
                      replay_decision=replay["decision"],
                      order_count_before_replay=count_before_replay,
                      order_count_after_replay=count_after_replay,
                      ledger=audit,
                      reason="synthetic virtual-time agenda and risk gates behaved as pre-registered")
        return result
    except (OSError, KeyError, TypeError, ValueError, RuntimeError, subprocess.TimeoutExpired) as exc:
        result["reason"] = str(exc)
        return result
    finally:
        (output / "result.json").write_text(
            json.dumps(result, indent=2, ensure_ascii=False, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, default=HERE / "protocol.json")
    parser.add_argument("--feed", type=Path, default=HERE / "synthetic_feed.csv")
    args = parser.parse_args()
    report = run_gate(args.output, protocol_path=args.protocol, feed_path=args.feed)
    print(json.dumps({"status": report["status"], "reason": report.get("reason"),
                      "result": str(args.output.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if report["status"] == "mechanism_passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
