from unittest.mock import Mock

import pytest

from tools import terminal_tool, terminal_tool_backends
from tools.environments import docker
from tools.terminal_scope import build_profile_terminal_scope, reset_terminal_scope, set_terminal_scope


@pytest.mark.parametrize("options", [
    {"persistent_filesystem": True}, {"volumes": ["/host:/container"]},
    {"host_cwd": "/host"},
    {"auto_mount_cwd": True}, {"forward_env": ["SECRET"]}, {"env": {"SECRET": "value"}},
    {"extra_args": ["--privileged"]}, {"shared_container_key": "shared"},
])
def test_no_profile_mode_rejects_explicit_access(options):
    with pytest.raises(ValueError, match="docker_profile_access=false"):
        docker.DockerEnvironment(image="unused", profile_access=False, network=False, **options)


@pytest.mark.parametrize("value", ["false", "true", None, 0, 1])
def test_profile_access_requires_boolean(value):
    with pytest.raises(ValueError, match="must be a boolean"):
        docker.DockerEnvironment(image="unused", profile_access=value)


def test_no_profile_mode_requires_no_network():
    with pytest.raises(ValueError, match="requires docker_network=false"):
        docker.DockerEnvironment(image="unused", profile_access=False, network=True)


def test_failed_docker_factory_never_falls_back_to_local(monkeypatch):
    local = Mock(side_effect=AssertionError("must not execute on host"))
    unavailable = Mock(side_effect=RuntimeError("Docker daemon unavailable"))
    monkeypatch.setitem(terminal_tool_backends._ENV_BUILDERS, "docker", unavailable)
    monkeypatch.setitem(terminal_tool_backends._ENV_BUILDERS, "local", local)
    with pytest.raises(RuntimeError, match="Docker daemon unavailable"):
        terminal_tool_backends._create_environment(
            "docker", image="unused", cwd="/workspace", timeout=1,
            container_config={"docker_profile_access": False})
    local.assert_not_called()


def test_no_profile_mode_never_reads_profile_mounts_proxy_or_env(monkeypatch):
    monkeypatch.setattr(docker, "_ensure_docker_available", lambda: None)
    monkeypatch.setattr(docker, "_image_uses_init_entrypoint", lambda *_: False)
    monkeypatch.setattr(docker, "_cgroup_limits_available", lambda *_: False)
    monkeypatch.setattr(docker, "reclaim_sandbox_files", lambda *_: None)
    monkeypatch.setattr(docker.DockerEnvironment, "_docker_run", lambda *_: "fake")
    monkeypatch.setattr(docker.DockerEnvironment, "init_session", lambda *_: None)
    forbidden = Mock(side_effect=AssertionError("profile access forbidden"))
    for name in ("_readonly_skill_mount_args", "_egress_proxy_args_for_docker", "_load_nara_env_vars"):
        monkeypatch.setattr(docker, name, forbidden)
    monkeypatch.setattr(docker.DockerEnvironment, "_attach_existing_container", forbidden)
    env = docker.DockerEnvironment(image="unused", profile_access=False, network=False)
    assert env._resolve_passthrough_env() == ({}, set())
    assert env._init_env_args == []
    assert env._run_env_values == {}
    assert env._persist_across_processes is False
    assert "-v" not in env._all_run_args
    assert "--network=none" in env._all_run_args
    forbidden.assert_not_called()


def test_terminal_config_routes_no_profile_mode(monkeypatch):
    monkeypatch.setenv("TERMINAL_DOCKER_PROFILE_ACCESS", "false")
    config = terminal_tool._get_env_config()
    assert terminal_tool_backends._container_config_from_config(config)["docker_profile_access"] is False


def test_profile_yaml_false_overrides_ambient_true(tmp_path, monkeypatch):
    monkeypatch.setenv("TERMINAL_DOCKER_PROFILE_ACCESS", "true")
    (tmp_path / "config.yaml").write_text("terminal:\n  docker_profile_access: false\n")
    token = set_terminal_scope(build_profile_terminal_scope(tmp_path))
    try:
        assert terminal_tool._get_env_config()["docker_profile_access"] is False
    finally:
        reset_terminal_scope(token)
