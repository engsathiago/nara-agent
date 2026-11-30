"""Prepare calibrated task-family protocols through the existing mission CLI."""

import hashlib
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from plugins.mission_control.study_curriculum_schema import zip_compiler_identity
from nara_cli.config import get_project_root
from plugins.mission_control import study_oracle_zip
from plugins.mission_control.study_docker_runner import IMAGE


FAMILY = "zip-manifest"
DOCKER_FAMILY = "zip-manifest-docker"


def register_oracle_cli(actions):
    actions.add_parser("study-oracles", help="List calibrated study task families")
    command = actions.add_parser("study-oracle-prepare", help="Calibrate and export a generated-curriculum protocol")
    command.add_argument("family", choices=[FAMILY, DOCKER_FAMILY])
    command.add_argument("output", type=Path)
    command.add_argument("--model", required=True, help="Installed local model to exercise through Nara")
    command.add_argument("--base-url", default="http://127.0.0.1:11434/v1")
    command.add_argument("--provider", choices=("custom", "ollama-cloud"), default="custom")


def _runtime(root):
    revision = subprocess.run(["git", "rev-parse", "HEAD"], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10, check=False)
    changes = subprocess.run(["git", "status", "--porcelain"], cwd=root, capture_output=True, text=True, encoding="utf-8", timeout=10, check=False)
    return {"commit": revision.stdout.strip() if revision.returncode == 0 else None,
            "dirty": bool(changes.stdout) if changes.returncode == 0 else None, "python": sys.version.split()[0]}


def _brief():
    return {"task_family": FAMILY, "version": 6,
            "teaching_schema": {"mode": "source-span-v1", "questions": list(study_oracle_zip.QUESTIONS)},
            "case_compiler": zip_compiler_identity(),
            "payload_schema": {"type": "object", "additionalProperties": False, "required": ["label", "content"],
                               "properties": {"label": {"type": "string", "minLength": 1, "maxLength": 40},
                                              "content": {"type": "string", "minLength": 1, "maxLength": 100}}},
            "case_contract": "Invent distinct short labels and UTF-8 file contents for development, "
                             "transfer and canary. Use a distinct case_id and group_id for each. Within each split the runtime selects the least canonical JSON seed by sorted keys and ASCII escaping. It "
                             "builds the archives using independent structural families. Keep the labels and "
                             "contents out of teaching material.",
            "questions": list(study_oracle_zip.QUESTIONS),
            "teaching_contract": "Choose 1-3 questions from the provided wording. Answer with the Python API "
                                 "method or attribute name, using the source, and cite its supporting span. "
                                 "Do not add a prose sentence around the answer. Select explanation_source_span_id for one "
                                 "supplied span discussing infolist, is_dir, or file_size; the runtime quotes it exactly.",
            "task_result": "The real Nara terminal inspects source.zip and writes manifest.json: sorted regular "
                           "member paths in files; integer total_file_bytes excluding directories; integer directory_count. "
                           "manifest.json must be valid JSON parseable by json.load. The validator computes truth "
                           "from actual ZipInfo records; do not generate an answer key."}


def prepare(output, model, base_url, provider="custom", family=FAMILY):
    if family not in {FAMILY, DOCKER_FAMILY} or (family == DOCKER_FAMILY and provider != "custom"):
        raise ValueError("unsupported oracle family or provider")
    parsed = urlsplit(base_url)
    local = parsed.scheme == "http" and parsed.hostname in {"127.0.0.1", "localhost", "::1"}
    cloud = parsed.scheme == "https" and parsed.netloc == "ollama.com" and parsed.path == "/v1"
    if parsed.username or parsed.password or parsed.query or parsed.fragment or not (
            (provider == "custom" and local) or (provider == "ollama-cloud" and cloud)):
        raise ValueError("oracle endpoint does not match its declared provider")
    if not isinstance(model, str) or not model.strip() or len(model) > 200:
        raise ValueError("oracle model must contain 1-200 characters")
    calibration = study_oracle_zip.calibrate()
    if not calibration["passed"]:
        raise ValueError("ZIP oracle calibration failed; protocol was not exported")
    output = output.expanduser().resolve()
    if output.exists():
        raise ValueError("oracle output must be a new directory; existing files are never overwritten")
    runtime_root = get_project_root()
    identity = _runtime(runtime_root)
    source = Path(study_oracle_zip.__file__).read_text(encoding="utf-8-sig")
    entrypoint = "main"
    if family == DOCKER_FAMILY:
        for name in ("study_docker_artifacts.py", "study_docker_runner.py"):
            source += "\n" + Path(__file__).with_name(name).read_text(encoding="utf-8-sig")
        entrypoint = "docker_main"
    output.mkdir(parents=True)
    hashes = {}
    for mode in ("validator", "transfer", "canary"):
        config = {"mode": mode, "model": model, "base_url": base_url, "provider": provider,
                  "runtime_root": str(runtime_root), "runtime_identity": identity}
        if family == DOCKER_FAMILY:
            config["dependency_roots"] = [str(Path(path).resolve()) for path in sys.path
                                          if Path(path).name == "site-packages" and Path(path).is_absolute()]
        body = source + "\nif __name__ == '__main__':\n    print(json.dumps(" + entrypoint + "(" + repr(config) + ")))\n"
        path = output / (mode + ".py")
        path.write_text(body, encoding="utf-8")
        hashes[mode] = hashlib.sha256(path.read_bytes()).hexdigest()
    brief = _brief()
    (output / "brief.json").write_text(json.dumps(brief, indent=2), encoding="utf-8")
    system = {"family": family, "model": model, "provider": provider,
              "runtime": identity, "oracle_sources": hashes}
    if family == DOCKER_FAMILY:
        system.update(image=IMAGE, execution="AIAgent terminal in disposable offline Docker",
                      max_iterations=6, run_budget_seconds=105)
    (output / "system.json").write_text(json.dumps(system, indent=2), encoding="utf-8")
    (output / "calibration.json").write_text(json.dumps({**calibration, "system": system}, indent=2), encoding="utf-8")
    protocol = {"objective": "Learn a reusable procedure for this task: " + brief["task_result"],
                "research_objective": "Python zipfile documentation: inspect ZIP archive members, directories and uncompressed sizes",
                "domains": ["docs.python.org"], "max_sources": 3, "research_seconds": 120,
                "source_urls": ["https://docs.python.org/3/library/zipfile.html"],
                "source_context": {"strategy": "lexical-spans-v1", "max_characters": 6000,
                                   "terms": ["infolist", "is_dir", "file_size"],
                                   "required_terms": ["infolist", "is_dir", "file_size"]},
                "evaluator": str(output / "transfer.py"), "system_file": str(output / "system.json"),
                "max_attempts": 2, "max_seconds": 1200, "timeout": 120, "minimum_candidate_score": 1.0,
                "curriculum": {"brief_file": str(output / "brief.json"), "validator": str(output / "validator.py"),
                               "canary_evaluator": str(output / "canary.py"), "minimum_score": 1.0, "minimum_gain": 0.01,
                               "max_generations": 3}}
    path = output / "protocol.json"
    path.write_text(json.dumps(protocol, indent=2), encoding="utf-8")
    return {"protocol_file": str(path), "calibration": calibration, "system": system,
            "status": "prepared", "model_executed": False}


def oracle_command(args):
    if args.mission_action == "study-oracles":
        return [{"family": FAMILY, "execution": "Nara terminal over an actual temporary ZIP",
                 "model_backend": "local HTTP", "calibration": study_oracle_zip.calibrate()},
                {"family": DOCKER_FAMILY, "execution": "AIAgent terminal in disposable offline Docker",
                 "model_backend": "local HTTP", "image": IMAGE, "calibration": study_oracle_zip.calibrate()}]
    return prepare(args.output, args.model, args.base_url, args.provider, args.family)
