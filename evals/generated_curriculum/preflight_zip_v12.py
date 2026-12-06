"""Run the frozen v12 Docker evaluator against a scripted, unpaid HTTP model."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import shlex

from evals.generated_curriculum import run_zip_v12 as study
from evals.mission_gateway_turn_gate.run import _model_server
from plugins.mission_control.learning_runner import ProcessEvaluator


SCRIPT = """import json,zipfile
with zipfile.ZipFile('source.zip') as archive:
    rows=archive.infolist()
regular=[row for row in rows if not row.is_dir()]
with open('manifest.json','w') as output:
    json.dump({'files':sorted(row.filename for row in regular),'total_file_bytes':sum(row.file_size for row in regular),'directory_count':len(rows)-len(regular)},output)
print('v12-scripted-preflight')
"""


def run(root: Path, frozen_digest: str) -> dict:
    study.base._verify(root, frozen_digest)
    if (root / "generation.started").exists() or (root / "evaluation.started").exists():
        raise ValueError("preflight must precede paid inference")
    endpoint_file = root / "meter_endpoint.txt"
    if endpoint_file.exists():
        raise ValueError("meter endpoint is already present")
    seen = []

    def reply(body):
        if (body.get("model") != study.TEACHER or body.get("temperature") != 0.0
                or body.get("stream") is not False
                or {row["function"]["name"] for row in body.get("tools", [])} != {"terminal"}):
            raise ValueError("preflight route or terminal schema differs")
        results = [row for row in body["messages"] if row.get("role") == "tool"]
        if results:
            seen.append("v12-scripted-preflight" in str(results[-1]["content"]))
            return {"role": "assistant", "content": "Manifest complete."}
        return {"role": "assistant", "content": "", "tool_calls": [
            {"id": "v12-scripted-call", "type": "function",
             "function": {"name": "terminal", "arguments": json.dumps({"command": "python -c " + shlex.quote(SCRIPT)})}}]}

    with _model_server(reply) as (fake_url, fake_calls):
        if fake_url.startswith("http://127.0.0.1:11434"):
            raise RuntimeError("fake backend collided with Ollama")
        with study.Meter(study.EXECUTOR_BUDGET, upstream_url=fake_url + "/chat/completions") as meter:
            endpoint_file.write_text(meter.endpoint, encoding="ascii")
            try:
                evaluator = ProcessEvaluator(root / "protocol" / "transfer.py",
                                             root / "preflight-evidence", timeout=75)
                result = evaluator(None, {"case_id": "v12-unpaid-development-preflight",
                                          "members": [{"name": "probe/", "text": ""},
                                                      {"name": "probe/linha.txt", "text": "ok"}]})
            finally:
                endpoint_file.unlink(missing_ok=True)
    if result["score"] != 1 or seen != [True] or len(fake_calls) != 2 or not meter.valid():
        raise RuntimeError("scripted v12 evaluator did not finish through the meter")
    receipt = {"unpaid_scripted": True, "score": result["score"], "model_calls": len(fake_calls),
               "wire_models": [row["wire_model"] for row in meter.calls],
               "temperatures": [row["wire_temperature"] for row in meter.calls],
               "streaming": [row["stream"] for row in meter.calls],
               "meter": meter.receipt(), "evaluator_sha256": evaluator.sha256}
    study.base._write(root / "preflight.json", receipt)
    return receipt


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--frozen-sha256", required=True)
    args = parser.parse_args()
    print(json.dumps(run(args.root.resolve(), args.frozen_sha256), ensure_ascii=False))


if __name__ == "__main__":
    main()
