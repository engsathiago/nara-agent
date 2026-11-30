# Docker execution without profile access

`terminal.docker_profile_access: false` now selects an ephemeral Docker
execution context with no implicit credentials, skills/cache mounts, profile
environment forwarding or credential proxy. It requires `docker_network: false`
and rejects explicit host volumes/cwd, persistence, env forwarding, extra
Docker arguments and shared identity. Its input must be a boolean, and it
never reuses a container created by another process. The default remains true.
CLI, gateway and scoped configuration carry the same setting. Existing large
configuration maps were moved unchanged into small sibling modules to satisfy
the code-health gate.

The controlled probe uses `_create_environment` and the existing
`DockerEnvironment.execute` implementation, with a digest-pinned official image:
`python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7`.
Fixture files are transferred by tar over supervisor stdin into `/workspace`;
the artifact is returned over stdout. No host filesystem is bind mounted.
The [receipt](evidence/docker_isolation_probe_2026-11-30.json) records:

- fixture read/write and returned artifact pass;
- a synthetic profile/host secret is absent from the command environment;
- the Docker socket is absent, and daemon inspection confirms no bind mounts;
- host marker read/write and a symlink pointing outside the fixture fail;
- loopback connection fails with ECONNREFUSED, host/test-net connections with
  ENETUNREACH, and daemon inspection confirms network mode `none`;
- the host marker is unchanged and the probe container is removed.

The container's own scratch filesystem remains writable. This gate establishes
the tested host/profile/network boundary; it does not protect against a
compromised Docker daemon, VM host or selected image. No LLM was called and no
historical ZIP protocol was changed or regraded. A factory failure propagates
an error rather than selecting the local backend.

## Local runtime and rollback

Homebrew installed Colima 0.10.3, Lima 2.3.0 and Docker CLI 29.10.0 without sudo
or login service registration. The dedicated `nara-eval` VM uses Apple VZ,
2 CPUs, 2 GiB RAM, and 8 GiB root/data sparse disks. Actual initial disk use was
about 1.1 GiB VM plus 224 MiB data. Its daemon reports Docker 29.5.2.
Persisted configuration confirms `mounts: null`, `autoActivate: false`,
`forwardAgent: false`, `sshConfig: false`; no host home/tmp is mounted. Global
`docker context show` remains `default`. The VM is left running for the next
evaluation, with no probe containers left behind.

Use the explicit local socket, not a changed global context:

```sh
export DOCKER_HOST=unix:///Users/fate/.colima/nara-eval/docker.sock
export DOCKER_CONFIG=/Users/fate/.nara-eval-docker
```

To release VM resources: `colima stop nara-eval`. To remove only this dedicated
VM and its evaluation images/data: `colima delete nara-eval --data --force`.
These cleanup commands were documented, not executed. The initial launch
passed `COLIMA_HOME`, but observed state used `~/.colima/nara-eval`; the actual
socket and paths above are authoritative. No unrelated runtime was removed.

Installation and profile choices follow the official
[Colima installation](https://colima.run/docs/installation/),
[configuration](https://colima.run/docs/configuration/) and
[profile](https://colima.run/docs/profiles/) documentation.
