"""The ZIP study must freeze an oracle for the same provider used by its model."""

import sys

import pytest

from evals.generated_curriculum import run_zip_study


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
