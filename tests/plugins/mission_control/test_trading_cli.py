"""Trading commands call the same persistent domain store as the plugin tools."""

import argparse
import json

from plugins.mission_control.trading_cli import register_cli
from plugins.mission_control.trading_lab import TradingLab


def test_trading_cli_persists_lab_backtest_and_controls(tmp_path, monkeypatch, capsys):
    lab = TradingLab(tmp_path / "trading.db")
    monkeypatch.setattr(TradingLab, "open_default", classmethod(lambda cls: lab))
    parser = argparse.ArgumentParser()
    register_cli(parser)

    def run(*argv):
        args = parser.parse_args(argv)
        assert args.func(args) == 0
        return json.loads(capsys.readouterr().out)

    created = run("init", "Cripto", "--asset", "BTC", "--benchmark", "BTC")
    lab_id = created["lab_id"]
    assert created["mode"] == "research"
    assert run("status")["labs"][0]["lab_id"] == lab_id

    source = tmp_path / "prices.csv"
    source.write_text("timestamp,asset,close\n2026-01-01,BTC,100\n2026-01-02,BTC,101\n"
                      "2026-01-03,BTC,99\n2026-01-04,BTC,105\n2026-01-05,BTC,110\n"
                      "2026-01-06,BTC,108\n", encoding="utf-8")
    first = run("backtest", lab_id, str(source))
    assert first["run_id"] == run("backtest", lab_id, str(source))["run_id"]
    assert run("status")["backtest_count"] == 1
    assert run("mode", lab_id, "paper")["mode"] == "paper"
    assert run("controls", lab_id, "--pause")["paused"] is True
    assert run("controls", lab_id, "--resume")["paused"] is False
    assert run("controls", lab_id, "--kill")["killed"] is True
    assert run("controls", lab_id, "--resume")["killed"] is True
    assert run("status", lab_id)["live_available"] is False


def test_trading_cli_rejects_invalid_amount_without_creating_lab(tmp_path, monkeypatch, capsys):
    lab = TradingLab(tmp_path / "trading.db")
    monkeypatch.setattr(TradingLab, "open_default", classmethod(lambda cls: lab))
    parser = argparse.ArgumentParser()
    register_cli(parser)
    args = parser.parse_args(["init", "Invalid", "--asset", "BTC", "--benchmark", "BTC",
                              "--starting-cash", "nan"])
    assert args.func(args) == 1
    assert json.loads(capsys.readouterr().out)["error"] == "ValueError"
    assert lab.status()["labs"] == []
