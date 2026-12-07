"""Gateway status reports a live process whose boot code predates the checkout."""

from types import SimpleNamespace

from nara_cli import gateway_status_notes


def test_status_warns_when_gateway_boot_commit_differs_from_checkout(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(gateway_status_notes, "get_nara_home", lambda: tmp_path)
    monkeypatch.setattr(
        "nara_cli.gateway_runtime.discover_gateway_endpoint",
        lambda home, timeout: SimpleNamespace(
            state="ready", endpoint=SimpleNamespace(code_sha="a" * 40)),
    )
    monkeypatch.setattr("nara_cli.version_info.installed_commit_sha", lambda: "b" * 40)

    assert gateway_status_notes.report_stale_gateway_code() is True
    output = capsys.readouterr().out
    assert "a" * 10 in output and "b" * 10 in output
    assert "nara gateway restart" in output
    assert "a" * 40 not in output and "b" * 40 not in output


def test_status_does_not_infer_skew_without_two_known_commits(monkeypatch, capsys, tmp_path):
    monkeypatch.setattr(gateway_status_notes, "get_nara_home", lambda: tmp_path)
    monkeypatch.setattr("nara_cli.version_info.installed_commit_sha", lambda: "a" * 40)
    for state, boot_sha in (("ready", "a" * 40), ("ready", None), ("inaccessible", "b" * 40)):
        monkeypatch.setattr(
            "nara_cli.gateway_runtime.discover_gateway_endpoint",
            lambda home, timeout: SimpleNamespace(
                state=state, endpoint=SimpleNamespace(code_sha=boot_sha)),
        )
        assert gateway_status_notes.report_stale_gateway_code() is False
    assert capsys.readouterr().out == ""


def test_named_profile_status_prints_code_skew_note(monkeypatch):
    called = []
    monkeypatch.setattr(gateway_status_notes, "report_stale_gateway_code", lambda: called.append(True))
    monkeypatch.setattr("nara_cli.profiles.get_active_profile_name", lambda: "homologacao")

    gateway_status_notes.print_standalone_by_config()

    assert called == [True]
