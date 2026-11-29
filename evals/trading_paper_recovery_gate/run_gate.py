"""Prove local paper-ledger recovery across worker crashes without any broker adapter."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import signal
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

from evals.trading_paper_recovery_gate.worker import AFTER_COMMIT, BEFORE_COMMIT
from plugins.mission_control.artifacts import ArtifactStore
from plugins.mission_control.contracts import EffectStatus, Mission, Receipt, Verification, VerificationStatus
from plugins.mission_control.receipts import ReceiptStore
from plugins.mission_control.store import MissionStore
from plugins.mission_control.trading_lab import TradingLab
from plugins.mission_control.verification import VerificationService


REPO = Path(__file__).resolve().parents[2]
LAB_ID = "paper-fixture"
STARTING_CASH = 1000.0
PRICE_CSV = "timestamp,asset,close\n2026-01-01,BTC,99\n2026-01-02,BTC,100\n"
CRITERION = "One paper fill per prepared key; balance reconciles after worker crash"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _audit_ledger(db: Path, expected_count: int) -> dict[str, float | int]:
    with sqlite3.connect(db) as conn:
        summary = conn.execute(
            "SELECT COUNT(*), COALESCE(SUM(quantity), 0), "
            "COALESCE(SUM(notional + fees), 0) FROM trading_paper_orders WHERE lab_id = ?",
            (LAB_ID,),
        ).fetchone()
        account = conn.execute("SELECT cash FROM trading_accounts WHERE lab_id = ?", (LAB_ID,)).fetchone()
        position = conn.execute(
            "SELECT quantity FROM trading_positions WHERE lab_id = ? AND asset = 'BTC'", (LAB_ID,),
        ).fetchone()
    count, filled_quantity, spent = summary
    if (count != expected_count or account is None or position is None
            or not math.isclose(filled_quantity, expected_count, abs_tol=1e-9)
            or not math.isclose(position[0], filled_quantity, abs_tol=1e-9)
            or not math.isclose(account[0], STARTING_CASH - spent, abs_tol=1e-9)):
        raise ValueError("paper ledger count, position, and cash do not reconcile")
    return {"order_count": count, "quantity": filled_quantity,
            "cash": account[0], "total_spent": spent}


def _prepare(missions: MissionStore, mode: str) -> str:
    mission_id = f"paper-recovery-{mode}"
    missions.create(Mission(
        mission_id=mission_id, objective=f"Reconcile a local paper fill after {mode}-commit crash",
        completion_criteria=[CRITERION], runtime_version="paper-recovery-v1",
    ), actor_id="fixture", idempotency_key=f"{mode}:create")
    missions.transition(mission_id, "planned", idempotency_key=f"{mode}:planned")
    missions.transition(mission_id, "running", idempotency_key=f"{mode}:running")
    ReceiptStore(missions).prepare(Receipt(
        receipt_id=f"paper-fill-{mode}", mission_id=mission_id,
        task_id=f"tick-{mode}", intention="simulate exactly one BTC purchase in local paper ledger",
        agent_id="paper-worker", tool="trading_lab.paper_order", target=LAB_ID,
        idempotency_key=f"paper-fixture:tick-{mode}",
    ))
    return mission_id


def _worker(root: Path, mode: str) -> int:
    environment = os.environ.copy()
    environment["NARA_HOME"] = str(root / "profile")
    process = subprocess.Popen(  # health: allow HX006 -- bounded wait terminates and reaps the process group
        [sys.executable, "-m", "evals.trading_paper_recovery_gate.worker",
         "--database", str(root / "trading.db"), "--mode", mode,
         "--idempotency-key", f"tick-{mode}"],
        cwd=REPO, env=environment, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, start_new_session=True,
    )
    try:
        return process.wait(timeout=20)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGTERM)
        try:
            return process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)
            raise TimeoutError(f"paper worker {mode} exceeded deadline") from None


def _resume(root: Path, mode: str, expected_count: int, dataset_hash: str) -> dict[str, Any]:
    mission_id = f"paper-recovery-{mode}"
    receipt_id = f"paper-fill-{mode}"
    missions = MissionStore(root / "missions.db")
    receipts = ReceiptStore(missions)
    prior = receipts.get(mission_id, receipt_id)
    if prior is None:
        raise RuntimeError("prepared paper receipt missing after restart")
    if prior.effect_status is EffectStatus.CONFIRMED:
        audit = _audit_ledger(root / "trading.db", expected_count)
        return {"status": "passed", "receipt_status": "confirmed", "audit": audit}
    if prior.effect_status is not EffectStatus.PENDING:
        raise RuntimeError("unexpected paper receipt state after restart")

    # SQLite is the sole destination for paper fills. Retrying this exact key
    # either reads the committed order or atomically creates the one missing fill.
    order = TradingLab(root / "trading.db").paper_order(
        LAB_ID, "BTC", "buy", 1.0, 100.0, idempotency_key=f"tick-{mode}",
    )
    audit = _audit_ledger(root / "trading.db", expected_count)
    evidence_path = root / f"order-{mode}.json"
    evidence_path.write_text(json.dumps({
        "dataset_sha256": dataset_hash, "order": order, "ledger_audit": audit,
    }, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    artifacts = ArtifactStore(missions, root / "artifacts")
    artifact = artifacts.put_file(
        mission_id, evidence_path, producer_id="paper-recovery-coordinator",
        media_type="application/json",
    )
    receipts.settle(
        mission_id, receipt_id, EffectStatus.CONFIRMED,
        observed_result={"paper_order_id": order["order_id"], "dataset_sha256": dataset_hash},
        artifact_ids=[artifact.artifact_id], destination_operation_id=order["order_id"],
        verification_method="fresh-process SQLite ledger reconciliation",
        verification_status=VerificationStatus.PASS,
        idempotency_key=f"{mode}:confirmed",
    )
    VerificationService(missions, artifacts).record(Verification(
        verification_id=f"verify-paper-{mode}", mission_id=mission_id,
        criterion=CRITERION, verifier_id="paper-ledger-verifier",
        executor_id="paper-worker", status=VerificationStatus.PASS,
        evidence_artifact_ids=[artifact.artifact_id],
        method="independent ledger count, holdings, cash, and receipt check",
        explanation="one local paper fill remained after process crash",
    ))
    missions.transition(mission_id, "verifying", idempotency_key=f"{mode}:verifying")
    missions.transition(mission_id, "completed", idempotency_key=f"{mode}:completed")
    return {"status": "passed", "receipt_status": "confirmed", "audit": audit,
            "paper_order_id": order["order_id"], "artifact_id": artifact.artifact_id}


def run_gate(root: Path) -> dict[str, Any]:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=False)
    result: dict[str, Any] = {"gate": "local paper trading process recovery", "status": "blocked",
                              "scope": "frozen synthetic ticks; no live feed or broker adapter"}
    try:
        prices = root / "synthetic-prices.csv"
        prices.write_text(PRICE_CSV, encoding="utf-8")
        engine = TradingLab(root / "trading.db")
        engine.create_lab("Paper recovery fixture", ["BTC"], benchmark="BTC",
                          mode="paper", lab_id=LAB_ID, starting_cash=STARTING_CASH,
                          limits={"max_order_notional": 200, "max_position_notional": 500})
        dataset = engine.import_csv(prices)
        if dataset["rows"][-1]["close"] != 100 or engine.status()["live_available"] is not False:
            raise RuntimeError("frozen paper input or live-mode boundary changed")
        dataset_hash = _sha256(prices)
        result["dataset_sha256"] = dataset_hash
        missions = MissionStore(root / "missions.db")
        for mode, expected_exit in (("after", AFTER_COMMIT), ("before", BEFORE_COMMIT)):
            mission_id = _prepare(missions, mode)
            prior_count = engine.status()["paper_order_count"]
            worker_exit = _worker(root, mode)
            if worker_exit != expected_exit:
                raise RuntimeError(f"paper worker {mode} exited {worker_exit}")
            if mode == "after":
                engine.set_controls(LAB_ID, paused=True)
            first = _resume(root, mode, prior_count + 1, dataset_hash)
            events = len(MissionStore(root / "missions.db").events(mission_id))
            second = _resume(root, mode, prior_count + 1, dataset_hash)
            events_after_retry = len(MissionStore(root / "missions.db").events(mission_id))
            state = MissionStore(root / "missions.db").reconstruct(mission_id)
            if mode == "after":
                engine.set_controls(LAB_ID, paused=False)
            result[mode] = {"worker_exit_code": worker_exit,
                            "order_count_before": prior_count,
                            "order_count_after": first["audit"]["order_count"],
                            "order_count_after_retry": second["audit"]["order_count"],
                            "event_count": events, "event_count_after_retry": events_after_retry,
                            "mission_status": state.status.value,
                            "receipt_status": first["receipt_status"],
                            "artifact_id": first["artifact_id"],
                            "cash": first["audit"]["cash"],
                            "quantity": first["audit"]["quantity"]}
        final = _audit_ledger(root / "trading.db", 2)
        result["final_ledger"] = final
        if all(result[mode]["mission_status"] == "completed"
               and result[mode]["receipt_status"] == "confirmed"
               and result[mode]["order_count_after"] == result[mode]["order_count_after_retry"]
               and result[mode]["event_count"] == result[mode]["event_count_after_retry"]
               for mode in ("after", "before")):
            result.update(status="passed", reason="both crash boundaries reconciled without duplicate paper fills")
        else:
            result.update(status="failed", reason="paper recovery invariants failed")
        return result
    except (OSError, RuntimeError, ValueError, TimeoutError) as exc:
        result["reason"] = str(exc)
        return result
    finally:
        (root / "result.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    args = parser.parse_args()
    result = run_gate(args.root)
    print(json.dumps({"status": result["status"], "reason": result.get("reason"),
                      "result": str(args.root.resolve() / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
