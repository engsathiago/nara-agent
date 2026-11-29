"""A settled paper order survives restart and control changes without duplicate fills."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest

from plugins.mission_control.trading_lab import TradingLab


def test_replay_after_pause_is_idempotent_and_conflicting_key_is_rejected(tmp_path):
    path = tmp_path / "trading.db"
    first = TradingLab(path)
    first.create_lab("Paper", ["BTC"], benchmark="BTC", mode="paper", lab_id="paper")
    receipt = first.paper_order("paper", "BTC", "buy", 1, 100, idempotency_key="tick-1")
    first.set_controls("paper", paused=True)

    recovered = TradingLab(path)
    assert recovered.paper_order("paper", "BTC", "buy", 1, 100,
                                 idempotency_key="tick-1")["order_id"] == receipt["order_id"]
    with pytest.raises(ValueError, match="idempotency key"):
        recovered.paper_order("paper", "BTC", "buy", 2, 100, idempotency_key="tick-1")
    assert recovered.status("paper")["paper_order_count"] == 1
    assert recovered.positions("paper")[0]["cash"] == pytest.approx(9899.84995)


def test_concurrent_replays_settle_one_paper_fill(tmp_path):
    path = tmp_path / "trading.db"
    TradingLab(path).create_lab("Paper", ["BTC"], benchmark="BTC",
                                mode="paper", lab_id="paper")
    barrier = Barrier(8)

    def submit():
        barrier.wait()
        return TradingLab(path).paper_order("paper", "BTC", "buy", 1, 100,
                                            idempotency_key="one-tick")["order_id"]

    with ThreadPoolExecutor(max_workers=8) as pool:
        identifiers = list(pool.map(lambda _: submit(), range(8)))

    assert len(set(identifiers)) == 1
    assert TradingLab(path).status("paper")["paper_order_count"] == 1
    assert TradingLab(path).positions("paper")[0]["quantity"] == pytest.approx(1)
