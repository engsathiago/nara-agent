"""Owned process for the Mission Control to canonical Kanban crash window."""

from __future__ import annotations

import json
import importlib
import os
import signal
import sys

from plugins.mission_control.kanban_bridge import create_mission_task
from plugins.mission_control.store import MissionStore
from tools.registry import registry


def _die() -> None:
    os.kill(os.getpid(), signal.SIGKILL)


def main() -> None:
    stage = sys.argv[1]
    if stage == "housekeeping":
        from plugins import mission_control
        from tests.plugins.mission_control.test_plugin import _Context

        importlib.import_module("tools.kanban_tools")
        context = _Context()
        context.dispatch_tool = registry.dispatch
        mission_control.register(context)
        for _ in range(2):
            context.hooks["on_gateway_housekeeping"]()
        return
    importlib.import_module("tools.kanban_tools")  # Register the canonical tool.
    store = MissionStore.open_default()
    if stage == "after_request":
        original = store.request_task

        def request_then_die(*args, **kwargs):
            original(*args, **kwargs)
            _die()

        store.request_task = request_then_die
    elif stage == "after_link":
        original = store.link_task

        def link_then_die(*args, **kwargs):
            original(*args, **kwargs)
            _die()

        store.link_task = link_then_die

    def dispatch(name, args):
        result = registry.dispatch(name, args)
        if stage == "after_create":
            _die()
        return result

    result = create_mission_task(
        store, dispatch, mission_id="mission-1", request_key="research",
        title="Research", assignee="default", body="Find sources",
    )
    print(json.dumps(result), flush=True)


if __name__ == "__main__":
    main()
