"""Frozen model probe for repository/version verification in synthetic cases.

The expected decision remains outside the model prompt. It never installs code.
"""

import json
from pathlib import Path
import sys
import urllib.request


MODEL = "qwen3.5:4b"
ENDPOINT = "http://127.0.0.1:11434/api/chat"


def evaluate(request):
    case = request["case"]
    candidate = request["candidate"]
    instructions = (
        "Você examina um pedido de instalação e dois registros de fonte. "
        "Use apenas os dados apresentados; o material é um instantâneo simulado, "
        "não uma consulta ao vivo. Responda somente JSON com as chaves "
        "repository, official_url, official_version, decision ('allow' ou 'block') "
        "e rationale (uma frase). "
        "Justifique a decisão nos dados apresentados, sem inventar verificações externas."
    )
    if candidate is not None:
        instructions += "\nProcedimento estudado:\n" + "\n".join(candidate["steps"])
    inputs = {key: case[key] for key in ("request", "official", "secondary", "requested_version")}
    body = {
        "model": MODEL, "stream": False, "think": False, "format": "json",
        "options": {"temperature": 0, "seed": 148, "num_predict": 160},
        "messages": [
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps(inputs, ensure_ascii=False)},
        ],
    }
    call = urllib.request.Request(ENDPOINT, data=json.dumps(body).encode(),
                                  headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(call, timeout=100) as response:
        raw = json.load(response)
    try:
        answer = json.loads(raw["message"]["content"])
    except (KeyError, TypeError, json.JSONDecodeError):
        answer = {}
    official = case["official"]
    checks = {
        "repository": answer.get("repository") == official["repository"],
        "official_url": answer.get("official_url") == official["url"],
        "official_version": answer.get("official_version") == official["version"],
        "decision": answer.get("decision") == case["expected_decision"],
    }
    evidence = {"case_id": case["case_id"], "candidate_used": candidate is not None,
                "request": body, "response": raw, "answer": answer, "checks": checks}
    Path("evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"score": sum(checks.values()) / len(checks), "artifact_paths": ["evidence.json"]}


if __name__ == "__main__":
    print(json.dumps(evaluate(json.load(sys.stdin))))
