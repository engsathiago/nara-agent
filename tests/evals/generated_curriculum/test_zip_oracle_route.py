"""The ZIP study must freeze an oracle for the same provider used by its model."""

import sys
from io import BytesIO
import json

import pytest

from evals.generated_curriculum import run_zip_study


def test_local_cloud_teacher_uses_separate_pinned_local_student(tmp_path, monkeypatch):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setattr(run_zip_study.tempfile, "mkdtemp", lambda **kwargs: str(profile))
    models = {"models": [
        {"name": "glm-5.4:cloud", "digest": "teacher-digest", "size": 0},
        {"name": "qwen3.5:4b", "digest": "student-digest", "size": 1},
    ]}
    monkeypatch.setattr(run_zip_study, "urlopen", lambda *_args, **_kwargs:
                        BytesIO(json.dumps(models).encode()))
    monkeypatch.setattr(sys, "argv", ["run_zip_study", "--model", "glm-5.4:cloud",
                                      "--evaluation-model", "qwen3.5:4b"])

    class Prepared(Exception):
        pass

    def capture(_repo, _root, _env, label, *args):
        assert label == "prepare"
        assert args[-2:] == ("--model", "qwen3.5:4b")
        raise Prepared

    monkeypatch.setattr(run_zip_study, "cli", capture)
    with pytest.raises(Prepared):
        run_zip_study.main()
    assert json.loads((profile / "config.yaml").read_text())["model"]["default"] == "glm-5.4:cloud"
    identity = json.loads((profile / "model.json").read_text())
    assert identity["digest"] == "teacher-digest"
    assert identity["evaluation_model_digest"] == "student-digest"


@pytest.mark.parametrize(("panel_flag", "model"), [
    (None, "glm-5.4:cloud"),
    ("--fixed-panel-v5-native-canary", "glm-5.3-flash:cloud"),
])
def test_cloud_study_prepares_cloud_oracle_before_enqueuing(tmp_path, monkeypatch, panel_flag, model):
    profile = tmp_path / "profile"
    profile.mkdir()
    monkeypatch.setattr(run_zip_study.tempfile, "mkdtemp", lambda **kwargs: str(profile))
    monkeypatch.setenv("OLLAMA_API_KEY", "test-only-key")
    argv = ["run_zip_study", "--provider", "ollama-cloud", "--model", model]
    if panel_flag:
        argv.append(panel_flag)
    monkeypatch.setattr(sys, "argv", argv)
    observed = []

    class Prepared(Exception):
        pass

    def capture(repo, root, env, label, *args):
        observed.append((label, args))
        raise Prepared

    monkeypatch.setattr(run_zip_study, "cli", capture)
    with pytest.raises(Prepared):
        run_zip_study.main()
    assert len(observed) == 1
    label, args = observed[0]
    assert label == "prepare"
    assert args[:2] == ("study-oracle-prepare", "zip-manifest")
    assert args[-4:] == ("--provider", "ollama-cloud", "--base-url", "https://ollama.com/v1")
