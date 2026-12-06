"""Operator CLI for the existing Trading Lab domain store."""

from __future__ import annotations

import argparse
import json
import sqlite3

from plugins.mission_control.trading_lab import MODES, TradingLab


def register_cli(parser: argparse.ArgumentParser) -> None:
    actions = parser.add_subparsers(dest="trading_action")

    init = actions.add_parser("init", help="Create a research, backtest, or paper lab")
    init.add_argument("name")
    init.add_argument("--asset", action="append", required=True, dest="assets")
    init.add_argument("--benchmark", required=True)
    init.add_argument("--starting-cash", type=float, default=10000.0)
    init.add_argument("--currency", default="USD")
    init.add_argument("--mode", choices=sorted(MODES), default="research")

    status = actions.add_parser("status", help="Inspect labs and counts")
    status.add_argument("lab_id", nargs="?")

    backtest = actions.add_parser("backtest", help="Run a reproducible historical simulation")
    backtest.add_argument("lab_id")
    backtest.add_argument("dataset_path")
    backtest.add_argument("--short-window", type=int, default=2)
    backtest.add_argument("--long-window", type=int, default=3)
    backtest.add_argument("--fee-bps", type=float, default=10.0)
    backtest.add_argument("--slippage-bps", type=float, default=5.0)

    mode = actions.add_parser("mode", help="Change lab mode; live is unavailable")
    mode.add_argument("lab_id")
    mode.add_argument("mode", choices=sorted(MODES))

    controls = actions.add_parser("controls", help="Pause or stop paper orders")
    controls.add_argument("lab_id")
    state = controls.add_mutually_exclusive_group(required=True)
    state.add_argument("--pause", action="store_const", const="pause", dest="control")
    state.add_argument("--resume", action="store_const", const="resume", dest="control")
    state.add_argument("--kill", action="store_const", const="kill", dest="control")

    parser.set_defaults(func=trading_command)


def _status(lab: TradingLab, args: argparse.Namespace):
    return lab.status(getattr(args, "lab_id", None))


def _init(lab: TradingLab, args: argparse.Namespace):
    return lab.create_lab(args.name, args.assets, benchmark=args.benchmark,
                          starting_cash=args.starting_cash, currency=args.currency,
                          mode=args.mode)


def _backtest(lab: TradingLab, args: argparse.Namespace):
    return lab.backtest(args.lab_id, args.dataset_path,
                        short_window=args.short_window, long_window=args.long_window,
                        fee_bps=args.fee_bps, slippage_bps=args.slippage_bps)


def _mode(lab: TradingLab, args: argparse.Namespace):
    return lab.set_mode(args.lab_id, args.mode)


def _controls(lab: TradingLab, args: argparse.Namespace):
    return lab.set_controls(args.lab_id,
                            paused=(args.control == "pause") if args.control != "kill" else None,
                            kill=True if args.control == "kill" else None)


_ACTIONS = {None: _status, "status": _status, "init": _init, "backtest": _backtest,
            "mode": _mode, "controls": _controls}


def trading_command(args: argparse.Namespace) -> int:
    lab = TradingLab.open_default()
    try:
        result = _ACTIONS[args.trading_action](lab, args)
    except (KeyError, OSError, sqlite3.Error, ValueError) as exc:
        print(json.dumps({"error": type(exc).__name__, "message": str(exc)}, ensure_ascii=False))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False))
    return 0
