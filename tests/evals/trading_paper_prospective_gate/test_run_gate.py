"""A frozen paper-feed protocol must gate ticks and reject modified source data."""

from pathlib import Path
import sqlite3

import pytest

from evals.trading_paper_prospective_gate.run_gate import HERE, run_gate


pytestmark = pytest.mark.platforms("posix")


def test_frozen_feed_enforces_session_risk_and_no_duplicate_replay(tmp_path: Path) -> None:
    root = tmp_path / "run"
    report = run_gate(root)

    assert report["status"] == "mechanism_passed"
    assert report["decisions"] == [
        "outside_session", "risk_blocked", "paper_filled", "outside_session"]
    assert report["ledger"]["order_count"] == 1
    assert report["ledger"]["cash"] == pytest.approx(919.87996)
    assert report["order_count_before_replay"] == report["order_count_after_replay"]
    assert report["future_period_proven"] is False
    assert report["real_order_sent"] is False
    assert (root / "sealed-protocol.json").read_bytes() == (HERE / "protocol.json").read_bytes()
    assert len(list(root.glob("tick-*.json"))) == 4
    with sqlite3.connect(root / "trading.db") as conn:
        assert conn.execute("SELECT COUNT(*) FROM trading_datasets").fetchone()[0] == 0


def test_changed_feed_is_rejected_before_creating_paper_account(tmp_path: Path) -> None:
    altered = tmp_path / "changed.csv"
    altered.write_bytes((HERE / "synthetic_feed.csv").read_bytes().replace(b"BTC,80", b"BTC,81"))
    root = tmp_path / "run"

    report = run_gate(root, feed_path=altered)

    assert report["status"] == "blocked"
    assert "feed hash" in report["reason"]
    assert not (root / "trading.db").exists()
    assert report["future_period_proven"] is False
