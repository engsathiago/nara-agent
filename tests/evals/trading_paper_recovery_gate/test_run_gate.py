"""Paper orders and mission receipts survive both sides of a worker crash."""

from pathlib import Path

import pytest

from evals.trading_paper_recovery_gate.run_gate import run_gate


pytestmark = pytest.mark.platforms("posix")


def test_paper_ledger_recovers_without_duplicate_fill_or_broker(tmp_path: Path) -> None:
    result = run_gate(tmp_path / "gate")

    assert result["status"] == "passed"
    assert result["final_ledger"]["order_count"] == 2
    assert result["final_ledger"]["quantity"] == pytest.approx(2)
    assert result["scope"] == "frozen synthetic ticks; no live feed or broker adapter"
    for mode in ("after", "before"):
        case = result[mode]
        assert case["order_count_after"] == case["order_count_before"] + 1
        assert case["order_count_after_retry"] == case["order_count_after"]
        assert case["event_count_after_retry"] == case["event_count"]
        assert case["receipt_status"] == "confirmed"
        assert case["mission_status"] == "completed"
        assert case["artifact_id"].startswith("sha256:")
