"""Summarize archived local ZIP scores. Never invokes an evaluator or a model."""

import gzip
import hashlib
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
EVIDENCE = ROOT / "research" / "evidence"


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def paired(rows):
    cases = {}
    for row in rows:
        arm = row["variant"]
        case = cases.setdefault(row["case_id"], {})
        if arm in case or arm not in {"baseline", "candidate"}:
            raise ValueError("Duplicate or unexpected variant")
        case[arm] = row["score"]
    if not cases or any(set(case) != {"baseline", "candidate"} for case in cases.values()):
        raise ValueError("Missing pair")
    baseline = sum(row["baseline"] for row in cases.values())
    candidate = sum(row["candidate"] for row in cases.values())
    return {"cases": cases, "baseline": baseline, "candidate": candidate,
            "mean_delta": (candidate - baseline) / len(cases),
            "regressions": [case for case, scores in cases.items() if scores["candidate"] < scores["baseline"]]}


def audit():
    result = {}
    for v in range(1, 5):
        compact = EVIDENCE / f"NARA_ZIP_NATIVE_CANARY_V{v}_2026-11-29.json"
        record = json.loads(compact.read_text())
        archive = record.get("raw_summary_archive", record.get("raw_archive"))
        raw = ROOT / archive["path"]
        panel = Path(__file__).with_name(f"zip_metadata_panel_v{v}.json")
        canary = Path(__file__).with_name(f"zip_metadata_canary_v{v}.json")
        if (digest(raw) != archive["sha256"] or digest(canary) != record["canary_panel_sha256"]
                or digest(panel) != record.get("panel_sha256", record.get("transfer_panel_sha256"))):
            raise ValueError(f"Frozen input or receipt mismatch for v{v}")
        cycle = json.loads(gzip.decompress(raw.read_bytes()))["progress"]["result"]
        usage = cycle["evaluator_usage"]
        rows = [{"case_id": row["case_id"], "variant": row["variant"], "score": row["result"]["score"]}
                for row in usage if row["phase"] == "holdout"]
        item = {"state": cycle["status"], "model_digest": record["model"]["digest"],
                "raw_sha256": digest(raw), "transfer_panel_sha256": digest(panel),
                "canary_panel_sha256": digest(canary), "holdout_rows_with_scores": rows,
                "practice_scores": [r["result"]["score"] for r in usage if r["phase"] == "development"],
                "native_skill_remaining": record["native_skill_remaining"]}
        if v == 1:
            item["transfer"] = paired(rows)
            item["native_canary_from_compact_receipt"] = paired(record["native_canary"]["observations"])
        result[f"local_v{v}"] = item

    previous = json.loads((EVIDENCE / "NARA_ZIP_PANEL_V7_2026-11-29.json").read_text())
    if result["local_v1"]["transfer_panel_sha256"] != previous["panel_sha256"]:
        raise ValueError("Unexpected transfer panel identity")
    result["earlier_run_same_panel"] = previous["paired_scores"]
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
