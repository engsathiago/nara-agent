"""Crash-injection worker for one local paper order; never contacts a broker."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

from plugins.mission_control.trading_lab import TradingLab


AFTER_COMMIT = 87
BEFORE_COMMIT = 88


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--mode", choices=("after", "before"), required=True)
    parser.add_argument("--idempotency-key", required=True)
    args = parser.parse_args()
    if args.mode == "before":
        os._exit(BEFORE_COMMIT)
    TradingLab(args.database).paper_order(
        "paper-fixture", "BTC", "buy", 1.0, 100.0,
        idempotency_key=args.idempotency_key,
    )
    os._exit(AFTER_COMMIT)


if __name__ == "__main__":
    raise SystemExit(main())
