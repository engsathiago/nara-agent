"""A CLI mission survives an abrupt IRC gateway process restart."""

import asyncio
import json
import sys
from types import SimpleNamespace

import pytest

from evals.mission_gateway_turn_gate import run as model_fixture
from evals.mission_gateway_turn_gate.run import MISSION_ID, _model_server
from evals.mission_surface_gate.run import _cli, _env
from gateway import platform_registry
from gateway.config import GatewayConfig, PlatformConfig
from gateway.platform_registry import PlatformEntry, PlatformRegistry
from gateway.run import GatewayRunner
from nara_cli.goals import load_goal
from nara_constants import get_nara_home
from tests.gateway._plugin_adapter_loader import load_plugin_adapter


def _resume_results(calls, start, request):
    observed = []
    for body in calls[start:]:
        messages = body.get("messages", [])
        last_user = max((i for i, row in enumerate(messages)
                         if row.get("role") == "user"), default=-1)
        if last_user < 0 or request not in str(messages[last_user].get("content")):
            continue
        resume_ids = set()
        for row in messages[last_user + 1:]:
            for call in row.get("tool_calls", []):
                function = call["function"]
                if function["name"] == "tool_call" and any(
                    item["name"] == "nara_mission_resume"
                    for item in json.loads(function["arguments"])["calls"]
                ):
                    resume_ids.add(call["id"])
            if row.get("role") == "tool" and row["tool_call_id"] in resume_ids:
                observed.append(json.loads(row["content"]))
    return observed


async def _gateway_process():
    module = load_plugin_adapter("irc")
    registry = PlatformRegistry()
    platform_registry.platform_registry = registry
    module.register(SimpleNamespace(register_platform=lambda **kw: registry.register(PlatformEntry(**kw))))
    runner = GatewayRunner(GatewayConfig(sessions_dir=get_nara_home() / "sessions"))
    adapter = module.IRCAdapter(PlatformConfig(enabled=True, typing_indicator=False,
                                               extra={"allowed_users": ["sender"]}))
    adapter.gateway_runner = runner
    runner.adapters = {adapter.platform: adapter}
    runner._wire_adapter_handlers(adapter)
    assert await adapter.connect()
    await asyncio.Event().wait()


async def _irc_turn(env, request):
    peer = asyncio.get_running_loop().create_future()

    def accepted(reader, writer):
        peer.set_result((reader, writer))

    async with await asyncio.start_server(accepted, "127.0.0.1", 0) as server:
        process = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "tests.plugins.test_irc_mission_resume",
            env={**env, "IRC_PORT": str(server.sockets[0].getsockname()[1])},
        )
        try:
            async with asyncio.timeout(65):
                reader, writer = await peer
                assert await reader.readline() == b"NICK testbot\r\n"
                assert (await reader.readline()).startswith(b"USER testbot ")
                writer.write(b":fixture 001 testbot :Welcome\r\n")
                await writer.drain()
                assert await reader.readline() == b"JOIN #fixture\r\n"
                writer.write(f":sender!user@localhost PRIVMSG testbot :{request}\r\n".encode())
                while line := await reader.readline():
                    if "Missão retomada." in line.decode():
                        assert line.startswith(b"PRIVMSG sender :")
                        break
                else:
                    pytest.fail("IRC peer disconnected before the assistant reply")
        finally:
            if process.returncode is None:
                process.kill()
            await process.wait()
            if peer.done():
                peer.result()[1].close()
                await peer.result()[1].wait_closed()
        return process.pid


@pytest.mark.asyncio
async def test_cli_mission_resumes_over_irc_after_process_restart(monkeypatch):
    home = get_nara_home()
    goal_text = "Retomar o planejamento pelo IRC"
    env = {**_env(home), "IRC_ALLOWED_USERS": "sender", "IRC_SERVER": "127.0.0.1",
           "IRC_USE_TLS": "false", "IRC_NICKNAME": "testbot", "IRC_CHANNEL": "#fixture"}
    pids = []
    _cli(env, "create", goal_text, "--criterion", "Uma sessão durável", "--mission-id", MISSION_ID)
    # Park the fixture goal after each reply so an autonomous follow-up cannot
    # supply either of the user turns counted below.
    original_reply = model_fixture._reply

    def fixture_reply(body):
        if any('"verdict": "blocked"' in str(row.get("content"))
               for row in body.get("messages", []) if row.get("role") == "system"):
            return {"role": "assistant", "content": '{"verdict":"blocked","reason":"Await user input"}'}
        return original_reply(body)

    monkeypatch.setattr(model_fixture, "_reply", fixture_reply)
    results = []
    with _model_server() as (url, calls):
        (home / "config.yaml").write_text(
            f"model:\n  provider: custom\n  default: fixture-model\n  base_url: {url}\n"
            "  api_key: fixture\nplatform_toolsets:\n  irc: [mission_control]\n",
            encoding="utf-8",
        )
        for turn in (1, 2):
            start = len(calls)
            request = f"Retome {MISSION_ID}, mensagem {turn}"
            pids.append(await _irc_turn(env, request))
            mission = _cli(env, "show", MISSION_ID, "--events")
            results.append(mission)
            # Count only responses following this incoming IRC message.
            observed = _resume_results(calls, start, request)
            assert any(result["mission_id"] == MISSION_ID
                       and result["session_id"] == mission["goal_ref"]["session_id"]
                       and result["event_count"] == 4 for result in observed), observed
    assert pids[0] != pids[1]
    assert results[0] == results[1]
    mission = results[0]
    assert mission["status"] == "running"
    assert load_goal(mission["goal_ref"]["session_id"]).goal == goal_text
    assert len(results[0]["events"]) == 4
    assert sum(row["event_type"] == "mission.goal_bound" for row in results[0]["events"]) == 1


if __name__ == "__main__":
    asyncio.run(_gateway_process())
