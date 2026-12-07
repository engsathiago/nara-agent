"""Opt-in real research, curriculum generation and terminal study in a disposable profile."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False), encoding="utf-8")


def finish_run(root, summary):
    """Persist the receipt and make a failed job visible to shell callers."""
    write_json(root / "summary.json", summary)
    print(json.dumps(summary, indent=2, ensure_ascii=False), flush=True)
    return 0 if summary["status"] == "completed" and summary["worker_exit"] == 0 else 1


def prepare_fixed_panel(folder, generated, *, native_canary=False, version=1):
    """Freeze human-authored transfer and optional disjoint native-skill canary cases."""
    if version not in {1, 2, 3, 4, 5, 6, 7, 8} or version in {2, 3, 4, 5, 6, 7, 8} and not native_canary:
        raise ValueError("ZIP panel v2-v8 requires native canary evaluation")
    panel_name = f"zip_metadata_panel_v{version}.json"
    panel = Path(__file__).with_name(panel_name)
    cases = folder / panel_name
    shutil.copyfile(panel, cases)
    protocol = {**{key: value for key, value in generated.items() if key != "curriculum"},
            "domains": ["docs.python.org", "raw.githubusercontent.com"],
            "source_urls": ["https://raw.githubusercontent.com/python/cpython/v3.14.0/Doc/library/zipfile.rst",
                            "https://docs.python.org/3.14/library/zipfile.html",
                            "https://docs.python.org/3.6/library/zipfile.html"],
            "cases_file": str(cases), "development_case_ids": ["development"],
            "minimum_candidate_score": 1.0}
    if native_canary:
        canary_name = f"zip_metadata_canary_v{version}.json"
        canary = folder / canary_name
        shutil.copyfile(Path(__file__).with_name(canary_name), canary)
        protocol["skill_admission"] = {
            "cases_file": str(canary), "evaluator": generated["curriculum"]["canary_evaluator"],
            "minimum_score": 1.0, "minimum_gain": 0.1, "evaluation_only": True}
        protocol["max_seconds"] = 2400
    if version in {2, 3, 4, 5, 6, 7, 8}:
        protocol["development_case_ids"] = {
            2: ["development-schema-v2", "development-order-v2"],
            3: ["development-filename-v3", "development-order-v3"],
            4: ["development-literal-v4", "development-bytes-v4"],
            5: ["development-types-v5", "development-nested-v5"],
            6: ["development-utf8-v6", "development-schema-v6"],
            7: ["development-nesting-v7", "development-bytes-v7"],
            8: ["development-branch-v8", "development-unicode-v8"],
        }[version]
        protocol["procedure_contract"] = {
            "artifact": "manifest.json",
            "output_fields": ["files", "total_file_bytes", "directory_count"],
            "ordered_field": "files"}
        protocol["objective"] += (" The procedure must name these exact output keys in one JSON schema step "
                                  "and explicitly say to sort files lexicographically before writing manifest.json.")
        protocol["max_attempts"] = 3
        protocol["max_seconds"] = 3600
    if version in {3, 4, 5, 6, 7, 8}:
        protocol["objective"] += (
            " For every regular ZIP member, the files array must contain the literal ZipInfo.filename"
            " archive member name, unchanged; do not prepend zipfile:// or any URI scheme."
            " Preserve nested relative paths exactly as returned by ZipInfo.filename.")
    if version == 4:
        protocol["objective"] += (
            " Before finishing, read manifest.json as JSON and verify that files equals"
            " the sorted list of regular members' literal ZipInfo.filename values, with"
            " exactly the three required keys and integer counts.")
    if version == 5:
        protocol["objective"] += (
            " Write files as a JSON array of literal ZipInfo.filename strings, never objects or URI values."
            " Before finishing, parse manifest.json and check that files equals the sorted regular-member"
            " filename list, total_file_bytes and directory_count are integers, and no fourth key exists.")
        protocol["max_seconds"] = 2400
    if version == 6:
        protocol["objective"] += (
            " Write files as a JSON array of literal ZipInfo.filename strings, not objects or URIs."
            " Read manifest.json back before finishing; verify all three required keys, sorted regular"
            " member names, UTF-8 byte counts and directory count, including empty archives.")
        protocol["max_seconds"] = 2400
    if version in {7, 8}:
        protocol["objective"] += (
            " Write files as a JSON array of unchanged ZipInfo.filename strings for regular members."
            " Read manifest.json back; verify exactly the three required keys, sorted file names,"
            " UTF-8 byte counts, directory count, and valid empty-array behavior.")
        protocol["max_seconds"] = 2400
    return protocol


def cli(repo, root, env, label, *args):
    result = subprocess.run([sys.executable, "-m", "nara_cli.main", "mission", *args],
                            cwd=repo, env=env, capture_output=True, text=True, encoding="utf-8",
                            timeout=60, check=False)
    (root / (label + ".stdout")).write_text(result.stdout, encoding="utf-8")
    (root / (label + ".stderr")).write_text(result.stderr, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(f"{label} exited {result.returncode}; inspect {root}")
    return json.loads(result.stdout)


def work(repo, root, env, *, native_canary=False, panel_version=1):
    deadline = time.monotonic() + (2700 if panel_version in {5, 6, 7, 8} else 3900 if panel_version in {2, 3, 4}
                                   else 2700 if native_canary else 1500)
    with (root / "work.stdout").open("w", encoding="utf-8") as stdout, (root / "work.stderr").open("w", encoding="utf-8") as stderr:
        child = subprocess.Popen([sys.executable, "-m", "nara_cli.main", "mission", "study-work"],
                                 cwd=repo, env=env, stdout=stdout, stderr=stderr)
        try:
            while True:
                try:
                    code = child.wait(timeout=30)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() >= deadline:
                        raise TimeoutError("live study outer deadline exhausted")
                    print("Study worker is still executing; archived progress remains in its profile.", flush=True)
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    child.kill()
                    child.wait(timeout=10)
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="qwen3.5:4b")
    parser.add_argument("--evaluation-model", help="Separate installed Ollama model for practice, transfer and canary")
    parser.add_argument("--provider", choices=["custom", "ollama-cloud"], default="custom")
    parser.add_argument("--curriculum-reasoning", choices=["none", "low"], default="none",
                        help="Reasoning effort for curriculum generation only; other auxiliary tasks stay at none")
    parser.add_argument("--fixed-panel", action="store_true",
                        help="Use the pre-authored four-case transfer panel without native skill admission")
    parser.add_argument("--fixed-panel-native-canary", action="store_true",
                        help="Add separate pre-authored native canaries in a disposable profile; rollback any activation")
    parser.add_argument("--fixed-panel-v2-native-canary", action="store_true",
                        help="Run new frozen ZIP cases and procedure preflight in a disposable profile")
    parser.add_argument("--fixed-panel-v3-native-canary", action="store_true",
                        help="Run preregistered ZIP v3 cases and filename procedure in a disposable profile")
    parser.add_argument("--fixed-panel-v4-native-canary", action="store_true",
                        help="Run independent ZIP v4 cases with bounded native canary in a disposable profile")
    parser.add_argument("--fixed-panel-v5-native-canary", action="store_true",
                        help="Run fresh ZIP v5 cases and native canary in a disposable profile")
    parser.add_argument("--fixed-panel-v6-native-canary", action="store_true",
                        help="Run new ZIP v6 cases with diagnostic source comparison and native canary")
    parser.add_argument("--fixed-panel-v7-native-canary", action="store_true",
                        help="Run preregistered ZIP v7 cases with nonmonetary limits and native canary")
    parser.add_argument("--fixed-panel-v8-native-canary", action="store_true",
                        help="Run fresh ZIP v8 cases with pinned cloud oracle and native canary")
    args = parser.parse_args()
    selected = sum((args.fixed_panel, args.fixed_panel_native_canary,
                    args.fixed_panel_v2_native_canary, args.fixed_panel_v3_native_canary,
                    args.fixed_panel_v4_native_canary, args.fixed_panel_v5_native_canary,
                    args.fixed_panel_v6_native_canary, args.fixed_panel_v7_native_canary,
                    args.fixed_panel_v8_native_canary))
    if selected > 1:
        parser.error("select only one fixed ZIP panel option")
    if args.fixed_panel_v5_native_canary and args.provider != "ollama-cloud":
        parser.error("ZIP v5 requires --provider ollama-cloud")
    if args.fixed_panel_v5_native_canary and args.model != "glm-5.3-flash:cloud":
        parser.error("ZIP v5 is frozen to glm-5.3-flash:cloud")
    if args.fixed_panel_v6_native_canary and (args.provider != "ollama-cloud" or args.model != "glm-5.3"):
        parser.error("ZIP v6 is frozen to ollama-cloud/glm-5.3")
    if args.fixed_panel_v7_native_canary and (args.provider != "ollama-cloud" or args.model != "glm-5.3"):
        parser.error("ZIP v7 is frozen to ollama-cloud/glm-5.3")
    if args.fixed_panel_v8_native_canary and (args.provider != "ollama-cloud" or args.model != "glm-5.3"):
        parser.error("ZIP v8 is frozen to ollama-cloud/glm-5.3")
    if args.provider == "ollama-cloud" and not os.environ.get("OLLAMA_API_KEY"):
        parser.error("OLLAMA_API_KEY must be provided in process environment for cloud probe")
    if args.evaluation_model and args.provider != "custom":
        parser.error("separate evaluation model requires the local Ollama endpoint")
    repo = Path(__file__).resolve().parents[2]
    if args.provider == "custom":
        with urlopen("http://127.0.0.1:11434/api/tags", timeout=10) as response:
            installed = json.load(response)["models"]
        by_name = {item["name"]: item for item in installed}
        if args.model not in by_name or (args.evaluation_model and args.evaluation_model not in by_name):
            parser.error("teacher and evaluation models must be listed by local Ollama")
        model = by_name[args.model]
        evaluation_model = by_name[args.evaluation_model or args.model]
    else:
        model = {"name": args.model, "digest": None, "size": None,
                 "immutable_weights_proven": False}
        evaluation_model = model
    root = Path(tempfile.mkdtemp(prefix="nara-live-zip-study-")).resolve()
    print(f"profile: {root}", flush=True)
    write_json(root / "model.json", {"name": model["name"], "digest": model["digest"], "size": model["size"],
                                      "evaluation_model": evaluation_model["name"],
                                      "evaluation_model_digest": evaluation_model["digest"]})
    write_json(root / "config.yaml", {
        "_setup_done": True,
        "model": {"provider": args.provider, "default": args.model,
                  "base_url": "http://127.0.0.1:11434/v1" if args.provider == "custom"
                              else "https://ollama.com/v1",
                  **({"api_key": "local-eval"} if args.provider == "custom" else {})},
        "memory": {"provider": "nara_temporal"},
        "auxiliary": {"transient_retries": 0,
                      "nara_curriculum": {"reasoning_effort": args.curriculum_reasoning},
                      "nara_source_selection": {"reasoning_effort": "none"},
                      "nara_media_study": {"reasoning_effort": "none"}},
    })
    shutil.copytree(repo / "extensions/nara_temporal_memory/nara_temporal", root / "plugins/nara_temporal")
    inherited = {"PATH", "PYTHONPATH", "SYSTEMROOT", "WINDIR", "TZ", "LANG"}
    if args.provider == "ollama-cloud":
        inherited.add("OLLAMA_API_KEY")
    env = {key: value for key, value in os.environ.items() if key in inherited}
    env["NARA_HOME"] = str(root)
    oracle_args = (["--provider", "ollama-cloud", "--base-url", "https://ollama.com/v1"]
                   if args.provider == "ollama-cloud" else [])
    prepared = cli(repo, root, env, "prepare", "study-oracle-prepare", "zip-manifest",
                   str(root / "protocol"), "--model", evaluation_model["name"], *oracle_args)
    if args.fixed_panel_v8_native_canary:
        generated_protocol = json.loads(Path(prepared["protocol_file"]).read_text(encoding="utf-8"))
        oracle_paths = (generated_protocol["evaluator"], generated_protocol["curriculum"]["canary_evaluator"])
        env["NARA_EVAL_CLOUD_ORACLE_SHA256"] = ",".join(
            hashlib.sha256(Path(path).read_bytes()).hexdigest() for path in oracle_paths)
    if selected:
        original = json.loads(Path(prepared["protocol_file"]).read_text(encoding="utf-8"))
        panel_protocol = root / "panel-protocol.json"
        write_json(panel_protocol, prepare_fixed_panel(root, original,
                         native_canary=args.fixed_panel_native_canary or args.fixed_panel_v2_native_canary
                                       or args.fixed_panel_v3_native_canary or args.fixed_panel_v4_native_canary
                                       or args.fixed_panel_v5_native_canary or args.fixed_panel_v6_native_canary
                                       or args.fixed_panel_v7_native_canary or args.fixed_panel_v8_native_canary,
                         version=8 if args.fixed_panel_v8_native_canary else 7 if args.fixed_panel_v7_native_canary
                                 else 6 if args.fixed_panel_v6_native_canary
                                 else 5 if args.fixed_panel_v5_native_canary
                                 else 4 if args.fixed_panel_v4_native_canary
                                 else 3 if args.fixed_panel_v3_native_canary
                                 else 2 if args.fixed_panel_v2_native_canary else 1))
        prepared["protocol_file"] = str(panel_protocol)
    gap_args = ["--impact", "3"]
    if args.fixed_panel_v6_native_canary:
        gap_args.extend(["--budget-usd", "2.0"])
    gap = cli(repo, root, env, "gap", "gap-record", "archive.zip-manifest",
              "ZIP manifest learning not yet demonstrated",
              "No real-model generated-curriculum transfer evidence exists for this model and runtime; "
              "this records an evidence gap, not an invented baseline failure.", *gap_args)
    job = cli(repo, root, env, "enqueue", "study-enqueue", gap["gap_id"],
              "--protocol-file", prepared["protocol_file"])
    write_json(root / "frozen.json", {"job_id": job["mission_id"], "protocol": job["constraints"]["protocol"],
                                     "oracle": prepared["system"], "model_digest": model["digest"],
                                     "evaluation_model": evaluation_model["name"],
                                     "evaluation_model_digest": evaluation_model["digest"],
                                     "study_config_sha256": hashlib.sha256((root / "config.yaml").read_bytes()).hexdigest(),
                                     "auxiliary_reasoning_effort": {"nara_source_selection": "none",
                                        "nara_curriculum": args.curriculum_reasoning, "nara_media_study": "none"}})
    code = work(repo, root, env,
                native_canary=args.fixed_panel_native_canary or args.fixed_panel_v2_native_canary
                              or args.fixed_panel_v3_native_canary or args.fixed_panel_v4_native_canary
                              or args.fixed_panel_v5_native_canary or args.fixed_panel_v6_native_canary
                              or args.fixed_panel_v7_native_canary or args.fixed_panel_v8_native_canary,
                panel_version=8 if args.fixed_panel_v8_native_canary else 7 if args.fixed_panel_v7_native_canary
                              else 6 if args.fixed_panel_v6_native_canary
                              else 5 if args.fixed_panel_v5_native_canary
                              else 4 if args.fixed_panel_v4_native_canary
                              else 3 if args.fixed_panel_v3_native_canary
                              else 2 if args.fixed_panel_v2_native_canary else 1)
    jobs = cli(repo, root, env, "jobs", "study-jobs")
    current = next(row for row in jobs if row["job_id"] == job["mission_id"])
    activated = bool(list((root / "skills").glob("nara-learned-*")))
    rollback = None
    if activated:
        rollback = cli(repo, root, env, "rollback", "study-rollback", job["mission_id"],
                       "--reason", "Disposable live validation completed")
    summary = {"profile": str(root), "job_id": job["mission_id"], "worker_exit": code,
               "status": current["status"], "progress": current["progress"],
               "model_digest": model["digest"], "activated_in_temporary_profile": activated,
               "evaluation_model": evaluation_model["name"],
               "evaluation_model_digest": evaluation_model["digest"],
               "rollback": rollback, "native_skill_remaining": bool(list((root / "skills").glob("nara-learned-*"))),
               "work_stdout_sha256": hashlib.sha256((root / "work.stdout").read_bytes()).hexdigest()}
    return finish_run(root, summary)


if __name__ == "__main__":
    raise SystemExit(main())
