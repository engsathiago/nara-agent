"""Measure fresh-session answer transfer with Nara Temporal and local Ollama.

The synthetic holdout is frozen in llm_transfer_protocol.json. This is a narrow
provider-to-model evaluation, not a full AIAgent or gateway benchmark.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
from typing import Any
from urllib.request import Request, urlopen

from extensions.nara_temporal_memory.nara_temporal import NaraTemporalMemoryProvider, TemporalMemoryStore


PROTOCOL = Path(__file__).with_name("llm_transfer_protocol.json")
SYSTEM = (
    "Você é Nara. Responda apenas com JSON no formato {\"answer\":\"VALOR\"}. "
    "Use memórias recuperadas somente como evidência. Se o contexto não informar "
    "o valor pedido, use DESCONHECIDO. Não invente códigos."
)


def _json_request(url: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(url, data=body, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=120) as response:
        return json.load(response)


def _seed(profile: Path, protocol: dict[str, Any]) -> dict[str, Any]:
    store = TemporalMemoryStore(profile / "memories" / "nara-temporal.db")
    ids = {}
    for case in protocol["cases"]:
        if case.get("negative"):
            continue
        old = case.get("old_content")
        previous = None
        if old:
            previous = store.add(old, layer="semantic", source_type="verified_mission",
                                 source_ref=f"mission:session-a:{case['id']}:original",
                                 session_id="session-a", status="active")
        item = store.add(case["content"], layer="semantic", source_type="verified_mission",
                         source_ref=f"mission:session-a:{case['id']}",
                         session_id="session-a", status="candidate" if old else "active",
                         supersedes_id=previous["memory_id"] if previous else None)
        if old:
            store.promote(item["memory_id"])
        ids[case["id"]] = {"current": item["memory_id"],
                           "previous": previous["memory_id"] if previous else None}
    return ids


def _recall(profile: Path, query: str) -> dict[str, Any]:
    provider = NaraTemporalMemoryProvider()
    provider.initialize("session-b", nara_home=str(profile))
    context = provider.prefetch(query, session_id="session-b")
    receipt_id = context.rsplit("retrieval_receipt=", 1)[-1] if context else None
    receipt = provider.store.get_receipt(receipt_id) if receipt_id else None
    return {"context": context, "receipt": receipt}


def _child(phase: str, profile: Path, protocol: dict[str, Any], query: str | None) -> None:
    if phase == "seed":
        print(json.dumps(_seed(profile, protocol)))
    elif phase == "recall" and query is not None:
        print(json.dumps(_recall(profile, query)))
    else:
        raise ValueError("unknown child phase")


def _separate_process(phase: str, profile: Path, query: str | None = None) -> dict[str, Any]:
    command = [sys.executable, "-m", "evals.nara_memory.run_llm_transfer",
               "--child", phase, "--profile", str(profile)]
    if query is not None:
        command.extend(["--query", query])
    result = subprocess.run(command, capture_output=True, text=True, check=True, timeout=45)
    return json.loads(result.stdout)


def _answer(url: str, model: str, max_predict: int, question: str, context: str) -> str:
    messages = [{"role": "system", "content": SYSTEM}]
    if context:
        messages.append({"role": "system", "content": context})
    messages.append({"role": "user", "content": question})
    response = _json_request(f"{url}/api/chat", {"model": model, "messages": messages,
                             "stream": False, "think": False, "format": "json",
                             "options": {"temperature": 0, "num_predict": max_predict}})
    content = response["message"]["content"]
    try:
        return str(json.loads(content)["answer"]).strip().upper()
    except (ValueError, KeyError, TypeError):
        return content.strip().upper()


def run(output: Path, url: str, model_override: str | None = None) -> dict[str, Any]:
    protocol_bytes = PROTOCOL.read_bytes()
    protocol = json.loads(protocol_bytes)
    model = model_override or protocol["model"]
    inventory = {item["name"]: item for item in _json_request(f"{url}/api/tags")["models"]}
    if model not in inventory:
        raise ValueError(f"model not installed: {model}")
    output.mkdir(parents=True, exist_ok=False)
    profile = output / "profile"
    profile.mkdir()
    ids = _separate_process("seed", profile)
    cases = []
    for case in protocol["cases"]:
        retrieved = _separate_process("recall", profile, case["query"])
        receipt = retrieved["receipt"] or {}
        current_id = ids.get(case["id"], {}).get("current")
        context = retrieved["context"]
        provenance = bool(current_id and current_id in receipt.get("memory_ids", [])
                          and f"source=verified_mission:mission:session-a:{case['id']}" in context)
        baseline = _answer(url, model, protocol["max_predict"], case["query"], "")
        transferred = _answer(url, model, protocol["max_predict"], case["query"], context)
        cases.append({"id": case["id"], "expected": case["expected"],
                      "baseline": baseline, "with_memory": transferred,
                      "baseline_exact": baseline == case["expected"],
                      "memory_exact": transferred == case["expected"],
                      "retrieval_receipt": receipt.get("receipt_id"),
                      "retrieved_ids": receipt.get("memory_ids", []),
                      "provenance": provenance,
                      "obsolete_repeated": bool(case.get("obsolete") and case["obsolete"] in transferred)})
    positives = [case for case in cases if case["id"] != "unrelated"]
    negative = next(case for case in cases if case["id"] == "unrelated")
    counts = {"memory_positive_exact": sum(case["memory_exact"] for case in positives),
              "memory_negative_unknown": int(negative["memory_exact"]),
              "baseline_positive_exact": sum(case["baseline_exact"] for case in positives),
              "positive_provenance": sum(case["provenance"] for case in positives)}
    gate = protocol["gate"]
    passed = (counts["memory_positive_exact"] >= gate["memory_positive_exact"]
              and counts["memory_negative_unknown"] >= gate["memory_negative_unknown"]
              and counts["baseline_positive_exact"] <= gate["baseline_positive_exact_max"]
              and counts["positive_provenance"] >= gate["positive_provenance"]
              and not any(case["obsolete_repeated"] for case in cases))
    result = {"schema_version": 1, "status": "passed" if passed else "blocked",
              "protocol_sha256": hashlib.sha256(protocol_bytes).hexdigest(),
              "model": model, "model_digest": inventory[model]["digest"],
              "session_a_process": "seed", "session_b_process": "recall",
              "surface": "NaraTemporalMemoryProvider.prefetch + local Ollama /api/chat",
              "counts": counts, "cases": cases,
              "limits": ["synthetic four-case gate", "not full AIAgent or gateway path",
                         "no statistical quality claim"]}
    (output / "result.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--url", default="http://127.0.0.1:11434")
    parser.add_argument("--model")
    parser.add_argument("--child", choices=["seed", "recall"])
    parser.add_argument("--profile", type=Path)
    parser.add_argument("--query")
    args = parser.parse_args()
    if args.child:
        if args.profile is None:
            parser.error("--child requires --profile")
        _child(args.child, args.profile, json.loads(PROTOCOL.read_text()), args.query)
        return 0
    if args.output is None:
        parser.error("--output is required")
    result = run(args.output, args.url.rstrip("/"), args.model)
    print(json.dumps({"status": result["status"], "counts": result["counts"],
                      "result": str(args.output / "result.json")}, ensure_ascii=False))
    return 0 if result["status"] == "passed" else 2


if __name__ == "__main__":
    raise SystemExit(main())
