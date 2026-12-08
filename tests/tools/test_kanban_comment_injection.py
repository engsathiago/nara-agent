"""Live operator-note injection into a running kanban worker.

``tools.kanban_tools.inject_new_comments_from_env`` polls the worker's task
for comments added *after* the run started and folds them into the live turn
via the agent's OUT-OF-BAND steer channel — so a user can talk to a running
task without the block→comment→unblock dance or a restart.

Verifies: no-op off a worker, watermark seeding (history isn't re-injected),
new comments steer, and own-authored comments are skipped.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

_WORKTREE = Path(__file__).resolve().parents[2]
if str(_WORKTREE) not in sys.path:
    sys.path.insert(0, str(_WORKTREE))

from nara_cli import kanban_db as kb
from nara_cli import kanban_db_connect as kbc
import tools.kanban_tools as kt


class FakeAgent:
    def __init__(self):
        self.steers: list[str] = []

    def steer(self, text: str) -> bool:
        self.steers.append(text)
        return True


@pytest.fixture
def worker_home(tmp_path, monkeypatch):
    home = tmp_path / "nara_home"
    home.mkdir()
    monkeypatch.setenv("NARA_HOME", str(home))
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for var in ("NARA_KANBAN_DB", "NARA_KANBAN_WORKSPACES_ROOT", "NARA_KANBAN_HOME", "NARA_KANBAN_BOARD", "NARA_KANBAN_COMMENT_CURSOR"):
        monkeypatch.delenv(var, raising=False)
    try:
        import nara_constants
        nara_constants._cached_default_nara_root = None  # type: ignore[attr-defined]
    except Exception:
        pass
    kb._INITIALIZED_PATHS.clear()
    # Reset module-level poll state so tests don't leak into each other.
    kt._comment_watermark.clear()
    kt._comment_poll_last_attempt = 0.0
    return home


def _unthrottle():
    """Bypass the inter-poll rate limit for deterministic tests."""
    kt._comment_poll_last_attempt = 0.0


def test_noop_without_worker_env(worker_home, monkeypatch):
    monkeypatch.delenv("NARA_KANBAN_TASK", raising=False)
    agent = FakeAgent()
    assert kt.inject_new_comments_from_env(agent) is False
    assert agent.steers == []


def test_seed_then_inject_new_comment(worker_home, monkeypatch):
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="live task")
        kb.add_comment(conn, tid, author="desktop", body="pre-existing note")
    finally:
        conn.close()

    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.setenv("NARA_PROFILE", "worker-bot")
    agent = FakeAgent()

    # First poll seeds the watermark past the existing thread — no injection.
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert agent.steers == []

    conn = kbc.connect()
    try:
        kb.add_comment(conn, tid, author="office:operator", body="actually use the v2 API")
    finally:
        conn.close()

    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is True
    assert len(agent.steers) == 1
    assert "v2 API" in agent.steers[0]
    assert "kanban_comment" in agent.steers[0]

    # Watermark advanced — a re-poll with no new comments injects nothing.
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert len(agent.steers) == 1


def test_frozen_cursor_delivers_note_before_first_poll(worker_home, monkeypatch):
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="live task")
        cursor = kb.add_comment(conn, tid, author="desktop", body="already in context")
        kb.add_comment(conn, tid, author="office:operator", body="arrived before first poll")
    finally:
        conn.close()
    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.setenv("NARA_PROFILE", "worker-bot")
    monkeypatch.setenv("NARA_KANBAN_COMMENT_CURSOR", str(cursor))
    agent = FakeAgent()

    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is True
    assert len(agent.steers) == 1
    assert "arrived before first poll" in agent.steers[0]
    assert "already in context" not in agent.steers[0]
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert len(agent.steers) == 1


def test_rejected_steer_retries_the_same_operator_note(worker_home, monkeypatch):
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="retry note")
        cursor = kb.add_comment(conn, tid, author="desktop", body="already in context")
        kb.add_comment(conn, tid, author="office:operator", body="use the revised plan")
    finally:
        conn.close()
    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.setenv("NARA_PROFILE", "worker-bot")
    monkeypatch.setenv("NARA_KANBAN_COMMENT_CURSOR", str(cursor))

    class RejectOnce(FakeAgent):
        def steer(self, text):
            self.steers.append(text)
            return len(self.steers) > 1

    agent = RejectOnce()
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is True
    assert len(agent.steers) == 2
    assert all("use the revised plan" in text for text in agent.steers)
    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert len(agent.steers) == 2


def test_worker_comment_stamps_exact_run(worker_home, monkeypatch):
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="worker reply", assignee="worker-bot")
        kb.recompute_ready(conn)
        claimed = kb.claim_task(conn, tid)
        monkeypatch.setenv("NARA_KANBAN_TASK", tid)
        monkeypatch.setenv("NARA_KANBAN_RUN_ID", str(claimed.current_run_id))
        monkeypatch.setenv("NARA_PROFILE", "worker-bot")
        kt._handle_comment({"task_id": tid, "body": "Done"})
        row = conn.execute(
            "SELECT run_id, json_extract(payload, '$.comment_id') FROM task_events "
            "WHERE task_id=? AND kind='comment_run'", (tid,),
        ).fetchone()
        assert row is not None
        assert tuple(row) == (claimed.current_run_id, kb.list_comments(conn, tid)[0].id)
    finally:
        conn.close()


def test_skips_own_authored_comments(worker_home, monkeypatch):
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="echo guard")
    finally:
        conn.close()

    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.setenv("NARA_PROFILE", "worker-bot")
    agent = FakeAgent()

    _unthrottle()
    kt.inject_new_comments_from_env(agent)  # seed

    conn = kbc.connect()
    try:
        kb.add_comment(conn, tid, author="worker-bot", body="i did a thing")
    finally:
        conn.close()

    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert agent.steers == []


def test_delegated_child_in_worker_process_neither_receives_nor_consumes_notes(worker_home, monkeypatch):
    """A delegate_task child inherits the worker's ``NARA_KANBAN_TASK``; operator notes
    address the worker, so the child must not be steered by them and must not advance the
    shared watermark (which would make the worker miss them) (#112817)."""
    from agent.delegation_context import delegated_child_context

    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="live task")
    finally:
        conn.close()
    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.setenv("NARA_PROFILE", "worker-bot")

    worker = FakeAgent()
    _unthrottle()
    assert kt.inject_new_comments_from_env(worker) is False  # seed

    conn = kbc.connect()
    try:
        kb.add_comment(conn, tid, author="desktop", body="operator note for the worker")
    finally:
        conn.close()

    child = FakeAgent()
    with delegated_child_context():
        _unthrottle()
        assert kt.inject_new_comments_from_env(child) is False
    assert child.steers == []

    _unthrottle()
    assert kt.inject_new_comments_from_env(worker) is True
    assert "operator note" in worker.steers[0]


def test_skips_own_authored_comments_without_env_profile(worker_home, monkeypatch):
    """Own comments are skipped even when ``NARA_PROFILE`` is absent: the
    injection filter resolves the worker's identity the same way the persisted
    write side does (env → ``NARA_HOME``-derived active profile), so a worker's
    own notes can never steer its live turn as fake operator messages."""
    conn = kbc.connect()
    try:
        tid = kb.create_task(conn, title="identity echo guard")
    finally:
        conn.close()

    monkeypatch.setenv("NARA_KANBAN_TASK", tid)
    monkeypatch.delenv("NARA_PROFILE", raising=False)
    monkeypatch.delenv("NARA_PROFILE_NAME", raising=False)
    agent = FakeAgent()

    _unthrottle()
    kt.inject_new_comments_from_env(agent)  # seed

    identity = kt._persisted_identity()
    assert identity != "worker"  # resolved from NARA_HOME, not the generic label

    conn = kbc.connect()
    try:
        kb.add_comment(conn, tid, author=identity, body="note to self")
    finally:
        conn.close()

    _unthrottle()
    assert kt.inject_new_comments_from_env(agent) is False
    assert agent.steers == []
