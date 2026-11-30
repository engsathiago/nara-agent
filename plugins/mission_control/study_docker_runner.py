"""Docker-only study worker, appended to the calibrated ZIP evaluator at export."""

import json
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
import tarfile
import time
import uuid

# Exporter places the frozen ZIP source and transfer helpers above this module.
if __name__ != "__main__":
    from plugins.mission_control.study_docker_artifacts import read_artifact, send_source
    from plugins.mission_control.study_oracle_zip import _bounded_turn_limit, _tool_trace, execute_case, main


IMAGE = "python@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7"
WORK = "/opt/nara-eval"


def _docker_agent(config, prompt, skill_name):
    from agent.skill_commands import build_preloaded_skills_prompt
    from run_agent import AIAgent
    from tools.environments.docker import DockerEnvironment
    from tools.terminal_tool_lifecycle import ensure_task_env, get_active_env

    task = sys.argv[2]
    env = ensure_task_env(task)
    if not isinstance(env, DockerEnvironment):
        raise RuntimeError("dedicated Docker environment unavailable")
    agent = None
    try:
        exe, cid = env._docker_exe, env._container_id
        state = json.loads(subprocess.check_output([exe, "inspect", cid], timeout=5))[0]
        hc = state["HostConfig"]
        if (state["Config"]["Image"] != IMAGE or state["Config"]["Labels"]["nara-task-id"] != task
                or hc["NetworkMode"] != "none" or hc["Privileged"] or hc["Binds"]
                or any(m["Type"] != "tmpfs" for m in state["Mounts"])
                or any(WORK == dest or WORK.startswith(dest.rstrip("/") + "/") for dest in hc["Tmpfs"])
                or env._profile_access or env._persistent or not env._session_scoped):
            raise RuntimeError("Docker environment does not match study isolation contract")
        Path("owned-container.id").write_text(state["Id"], encoding="ascii")
        source = Path("source.zip").read_bytes()
        send_source(exe, cid, source)
        if read_artifact(exe, cid, "source.zip") != source:
            raise RuntimeError("Docker fixture round-trip failed")
        preload = ""
        if skill_name:
            preload, loaded, missing = build_preloaded_skills_prompt([skill_name], task_id=task)
            if loaded != [skill_name] or missing:
                raise RuntimeError("native skill preload failed")
        agent = AIAgent(model=config["model"], provider="custom", base_url=config["base_url"], api_key="local-eval",
                        enabled_toolsets=["terminal"], session_id=task, quiet_mode=True,
                        max_iterations=6, run_budget_seconds=105, fallback_model=[], reasoning_config={"enabled": False},
                        skip_context_files=True, skip_memory=True, skip_background_review=True)
        agent.tools = [tool for tool in agent.tools if tool["function"]["name"] == "terminal"]
        agent.valid_tool_names = {tool["function"]["name"] for tool in agent.tools}
        if agent.valid_tool_names != {"terminal"}:
            raise RuntimeError("terminal unavailable")
        result = agent.run_conversation(user_message=prompt, system_message=preload or None, task_id=task)
        trace = _tool_trace(result["messages"])
        usage = {k: result.get(k) for k in ("completed", "failed", "interrupted", "turn_exit_reason", "api_calls")}
        trace.update(task_id=task, container_id=cid, image=IMAGE)
        Path("agent-tool-trace.json").write_text(json.dumps(trace), encoding="utf-8")
        if (get_active_env(task) is not env or env._container_id != cid
                or any(n != "terminal" for n in trace["tool_names"])):
            raise RuntimeError("agent tool or environment identity changed")
        if not usage["completed"]:
            if not _bounded_turn_limit(2, usage, trace):
                raise RuntimeError(f"agent did not finish: {usage['turn_exit_reason']}")
            usage["oracle_completion_mode"] = "turn_limit_scored_by_artifact"
        if read_artifact(exe, cid, "source.zip") != source:
            raise RuntimeError("source ZIP changed during evaluation")
        try:
            manifest = read_artifact(exe, cid, "manifest.json")
            if manifest is not None:
                Path("manifest.json").write_text(manifest.decode("utf-8-sig"), encoding="utf-8")
        except (ValueError, UnicodeError, tarfile.TarError):
            usage["invalid_manifest"] = True
        Path("usage.json").write_text(json.dumps(usage), encoding="utf-8")
        return usage
    finally:
        try:
            if agent is not None:
                agent.close()
        finally:
            env.cleanup(force_remove=True)
            env.wait_for_cleanup(timeout=10)


def _docker_execute(config):
    global _run_agent
    _run_agent = _docker_agent
    request = json.load(sys.stdin)
    if request.get("canary") and not re.fullmatch(r"[a-zA-Z0-9_-]{1,128}", request["canary"]["skill_name"]):
        raise ValueError("invalid canary skill name")
    answer = execute_case(request, config)
    answer["artifact_paths"] = ["source.zip", "evaluation.json", "usage.json", "agent-tool-trace.json"]
    if Path("manifest.json").is_file():
        answer["artifact_paths"].append("manifest.json")
    return answer


def _supervise(command, request, env, task, timeout=110):
    # Keep cleanup inside the caller's actual deadline, which a study may
    # shorten below its normal per-case limit when the job budget runs out.
    context = Path("evaluation-context.json")
    if context.exists():
        with context.open("rb") as source:
            data = source.read(1025)
        if len(data) > 1024:
            raise ValueError("evaluator deadline context exceeds 1 KiB")
        deadline = json.loads(data)["deadline_monotonic"]
        if isinstance(deadline, bool) or not isinstance(deadline, (int, float)) or not math.isfinite(deadline):
            raise ValueError("invalid evaluator deadline")
        timeout = min(timeout, deadline - time.monotonic() - 10)
        if timeout <= 0:
            raise TimeoutError("insufficient evaluator time for supervised Docker cleanup")
    with open("worker.stdout", "wb") as out, open("worker.stderr", "wb") as err:
        # The parent evaluator archives declared diagnostics even when this
        # supervisor exits without a score. AIAgent logs errors to its profile,
        # not necessarily stderr. Create the log before spawn so early failures
        # still have a valid declaration without dropping the process streams.
        agent_log = Path("profile/logs/agent.log")
        agent_log.parent.mkdir(parents=True, exist_ok=True)
        agent_log.touch(exist_ok=True)
        # The container cannot access this host-side declaration or profile.
        Path("evaluation-diagnostics.json").write_text(json.dumps({
            "artifact_paths": ["worker.stdout", "worker.stderr", str(agent_log)]}), encoding="utf-8")
        proc = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=out, stderr=err,
                                env=env, start_new_session=True)  # detached-spawn: ok — supervisor kills this owned group on timeout
        try:
            proc.communicate(request, timeout=timeout)
        finally:
            deadline = time.monotonic() + 7
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGKILL)  # windows-footgun: ok — dedicated macOS Colima evaluator
                proc.wait(timeout=1)
            identity = Path("owned-container.id")
            def remaining():
                seconds = deadline - time.monotonic()
                if seconds <= 0:
                    raise TimeoutError("dedicated Docker cleanup deadline exceeded")
                return seconds
            if proc.returncode and identity.is_file():
                cid = identity.read_text(encoding="ascii")
                if not re.fullmatch("[0-9a-f]{64}", cid):
                    raise RuntimeError("invalid supervisor container identity")
                remove = subprocess.run(["docker", "rm", "-f", cid], env=env,
                                        capture_output=True, timeout=remaining(), check=False)
                if remove.returncode and b"No such container" not in remove.stderr:
                    raise RuntimeError("Docker rejected evaluator cleanup")
            select = ["docker", "ps", "-aq", "--filter", "label=nara-agent=1", "--filter", "label=nara-task-id=" + task]
            ids = subprocess.check_output(select, env=env, timeout=remaining()).split()
            if ids:
                subprocess.run(["docker", "rm", "-f", *ids], env=env, stdout=subprocess.DEVNULL,
                               check=True, timeout=remaining())
                if subprocess.check_output(select, env=env, timeout=remaining()).strip():
                    raise RuntimeError("Docker study container still exists")
        return proc.returncode


def docker_main(config):
    if config["mode"] == "validator":
        return main(config)
    if len(sys.argv) == 3 and sys.argv[1] == "--study-child" and re.fullmatch(r"zip-study-[0-9a-f]{32}", sys.argv[2]):
        sys.path[:0] = [config["runtime_root"], *config["dependency_roots"]]
        return _docker_execute(config)
    home = Path(os.environ["NARA_HOME"]).resolve()
    if home != Path.cwd().resolve() / "profile":
        raise RuntimeError("study requires its own evaluator profile")
    task = "zip-study-" + uuid.uuid4().hex
    if sys.platform != "darwin":
        raise RuntimeError("Docker ZIP study requires the dedicated macOS Colima instance")
    import pwd
    owner = Path(pwd.getpwuid(os.getuid()).pw_dir)  # windows-footgun: ok — macOS-only Colima owner
    terminal = dict(backend="docker", cwd=WORK, docker_image=IMAGE, docker_profile_access=False,
                    docker_network=False, container_persistent=False, docker_persist_across_processes=False,
                    docker_orphan_reaper=False, docker_env={}, docker_volumes=[], docker_extra_args=[],
                    docker_forward_env=[], docker_mount_cwd_to_workspace=False,
                    container_cpu=1, container_memory=256, container_disk=0)
    (home / "config.yaml").write_text(json.dumps({"terminal": terminal, "skills": {"inline_shell": False},
                                                 "auxiliary": {"transient_retries": 0}}), encoding="utf-8")
    env = {"HOME": str(home), "NARA_HOME": str(home), "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin",
           "DOCKER_HOST": "unix://" + str(owner / ".colima/nara-eval/docker.sock"),
           "DOCKER_CONFIG": str(owner / ".nara-eval-docker"),
           "TERMINAL_ENV": "docker"}
    for key, val in terminal.items():
        if key != "backend":
            env["TERMINAL_" + key.upper()] = val if isinstance(val, str) else json.dumps(val)
    request = sys.stdin.buffer.read(1048577)
    if len(request) > 1048576:
        raise ValueError("study request too large")
    if _supervise([sys.executable, __file__, "--study-child", task], request, env, task):
        raise RuntimeError("Docker study worker failed; see worker.stderr")
    result = json.loads(Path("worker.stdout").read_text(encoding="utf-8-sig").strip().splitlines()[-1])
    result["artifact_paths"].extend(["worker.stdout", "worker.stderr"])
    return result
