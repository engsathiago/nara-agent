"""Mixed calls are rejected before preparation, including old frozen envelopes."""

import json
import sqlite3

import pytest

from plugins.mission_control.specialist_bindings import freeze_call
from plugins.mission_control.specialist_dispatch import _prepare
from tests.plugins.mission_control.test_scoped_specialist_dispatch import scoped_profile as profile_fixture, task
from tests.plugins.mission_control.test_specialist_dispatch import invoke


@pytest.fixture
def scoped_profile(tmp_path, monkeypatch):
    return profile_fixture.__wrapped__(tmp_path, monkeypatch)


@pytest.mark.parametrize("existing", [False, True], ids=["fresh", "frozen-replay"])
@pytest.mark.parametrize("action", [None, "spawn"], ids=["implicit-spawn", "explicit-spawn"])
def test_mixed_batch_refuses_before_binding_or_dispatch(scoped_profile, existing, action):
    home, _, hook, config = scoped_profile
    args = {"tasks": [{"goal": "Reply conventionally."}, task("Reply with scoped records.")]}
    if action:
        args["action"] = action
    path = home / "plugin-data/mission-control/specialist-bindings.db"
    if existing:
        # Persist the kind of mixed envelope admitted before this fix; replay
        # must refuse before loading its now-incompatible route configuration.
        build_args = {"tasks": args["tasks"]}
        freeze_call(args, "parent", "mixed-call", lambda: _prepare(build_args))
        with sqlite3.connect(path) as db:
            original = db.execute("SELECT payload FROM bindings").fetchall()
        config["delegation"]["backends"]["nara-measured"]["routes"][0]["model"] = "replacement-local"
        (home / "config.yaml").write_text(json.dumps(config))
    directive = invoke(hook, args, "mixed-call")
    assert directive["action"] == "error"
    assert "Mixed conventional and scoped" in directive["message"]
    if existing:
        with sqlite3.connect(path) as db:
            assert db.execute("SELECT payload FROM bindings").fetchall() == original
    else:
        assert not path.exists()
