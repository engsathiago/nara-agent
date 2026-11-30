"""Retain unscored evaluator failures without turning diagnostics into feedback."""

import hashlib
import json
from pathlib import Path
from tempfile import NamedTemporaryFile


LIMIT = 65536


class EvaluationFailure(ValueError):
    def __init__(self, message, evidence):
        self.evidence = evidence
        super().__init__(f"{message}; failure receipt: {evidence['path']}")


def _redact(text, secrets):
    for secret in secrets:
        if secret:
            text = text.replace(secret, "[REDACTED]")
    return text


def _save(root, content):
    digest = hashlib.sha256(content).hexdigest()
    path = root / digest[:2] / digest
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != content:
            raise ValueError("evaluator failure evidence changed")
    else:
        with NamedTemporaryFile("wb", dir=path.parent, delete=False) as output:
            output.write(content)
            staged = Path(output.name)
        staged.replace(path)
    return {"path": str(path), "sha256": digest, "bytes": len(content)}


def _text_evidence(root, name, value, secrets):
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    encoded = _redact(value or "", secrets).encode("utf-8")
    return {"name": name, "kind": "diagnostic_text", "truncated": len(encoded) > LIMIT,
            **_save(root, encoded[:LIMIT])}


def _read_local(workdir, name, limit):
    relative = Path(name)
    if relative.is_absolute() or not relative.parts or any(part in {"..", "."} for part in relative.parts):
        raise ValueError("diagnostic path must be local")
    current = workdir
    for part in relative.parts:
        current = current / part
        if current.is_symlink():
            raise ValueError("diagnostic symlinks are not accepted")
    if not current.resolve().is_relative_to(workdir.resolve()) or not current.is_file():
        raise ValueError("diagnostic file is missing or outside the evaluator")
    with current.open("rb") as source:
        return source.read(limit)


def _declared_diagnostics(root, workdir, secrets):
    declaration = workdir / "evaluation-diagnostics.json"
    if not declaration.exists():
        return [], None
    try:
        data = _read_local(workdir, declaration.name, 8193)
        if len(data) > 8192:
            raise ValueError("diagnostic declaration exceeds 8 KiB")
        payload = json.loads(data)
        names = payload.get("artifact_paths") if isinstance(payload, dict) else None
        if (not isinstance(names, list) or len(names) > 8
                or any(not isinstance(name, str) or not 1 <= len(name) <= 240 for name in names)):
            raise ValueError("diagnostic declaration needs up to eight relative paths")
        logs = []
        # Read enough beyond the archive cap to redact a credential crossing it.
        extra = max((len(secret.encode()) for secret in secrets), default=0)
        for name in names:
            value = _read_local(workdir, name, LIMIT + extra + 1)
            logs.append(_text_evidence(root, name, value, secrets))
        return logs, None
    except (ValueError, OSError) as exc:
        return [], _redact(str(exc), secrets)[:1000]


def archive_failure(root, workdir, request, evaluator_sha256, kind, reason, *, stdout=None, stderr=None,
                    returncode=None, timeout=None, secrets=()):
    """Archive bounded diagnostic text; never return a numeric task score."""
    root = Path(root)
    reason = _redact(str(reason), secrets)[:1000]
    logs = [_text_evidence(root, name, text, secrets)
            for name, text in (("stdout", stdout), ("stderr", stderr)) if text]
    declared, rejected = _declared_diagnostics(root, workdir, secrets)
    receipt = {"schema_version": 1, "kind": "evaluation_failure", "status": "unscored",
               "score": None, "failure_kind": kind, "reason": reason,
               "evaluator_sha256": evaluator_sha256,
               "request_sha256": hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest(),
               "returncode": returncode, "timeout_seconds": timeout,
               "diagnostics": logs + declared, "diagnostics_rejected": rejected}
    reference = _save(root, (json.dumps(receipt, sort_keys=True, indent=2) + "\n").encode())
    return EvaluationFailure(reason, reference)
