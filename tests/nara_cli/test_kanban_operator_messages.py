"""Office notes use the existing task comment bridge with exact run fencing."""

import pytest

from nara_cli import kanban_db as kb
from nara_cli.kanban_db_connect import connect_closing
from nara_cli.kanban_db_operator import accept_run_messages
from nara_cli.kanban_operator import post_worker_message, worker_messages


def test_operator_message_replays_once_and_stays_with_its_run(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    board = "office-messages"
    kb.create_board(board)
    with connect_closing(board=board) as conn:
        task_id = kb.create_task(conn, title="Write report", assignee="worker-a",
                                 board=board, idempotency_key="mission:report")
        kb.recompute_ready(conn)
        task = kb.claim_task(conn, task_id)
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, "owner_admitted", {"session_id": "session-a"},
                             run_id=task.current_run_id)
    args = dict(run_id=task.current_run_id, profile="worker-a", session_id="session-a",
                request_id="office-message-one", body="Please check the totals")

    first = post_worker_message(board, task_id, **args)
    assert first == {"comment_id": first["comment_id"], "status": "recorded", "replayed": False}
    assert post_worker_message(board, task_id, **args) == {**first, "replayed": True}
    with pytest.raises(ValueError, match="changed"):
        post_worker_message(board, task_id, **{**args, "body": "Different text"})
    assert post_worker_message(board, task_id, **{**args, "request_id": "office-message-two",
                                                   "allow_new": False}) is None
    with connect_closing(board=board) as conn:
        kb.add_comment(conn, task_id, "worker-a", "I checked the totals", run_id=task.current_run_id)
    messages = worker_messages(board, task_id, run_id=task.current_run_id, profile="worker-a")
    assert [(row["role"], row["body"]) for row in messages] == [
        ("operator", "Please check the totals"), ("worker", "I checked the totals")]

    with connect_closing(board=board) as conn:
        assert kb.block_task(conn, task_id, reason="try again", expected_run_id=task.current_run_id)
        assert accept_run_messages(conn, task_id, run_id=task.current_run_id,
                                   comment_ids=[first["comment_id"]]) == 0
        assert kb.unblock_task(conn, task_id)
        kb.recompute_ready(conn)
        next_run = kb.claim_task(conn, task_id)
        assert next_run.current_run_id != task.current_run_id
        kb.add_comment(conn, task_id, "worker-a", "Reply from next run", run_id=next_run.current_run_id)
    archived = worker_messages(board, task_id, run_id=task.current_run_id, profile="worker-a")
    assert [(row["role"], row["body"]) for row in archived] == [
        ("operator", "Please check the totals"), ("worker", "I checked the totals")]
    assert archived[0]["delivery"] == "recorded"
    assert post_worker_message(board, task_id, **args)["replayed"] is True
    assert post_worker_message(board, task_id, **{**args, "request_id": "office-message-three"}) is None


def test_replayed_operator_message_reports_confirmed_run_acceptance(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    board = "office-message-replay-status"
    kb.create_board(board)
    with connect_closing(board=board) as conn:
        task_id = kb.create_task(conn, title="Write report", assignee="worker-a", board=board)
        kb.recompute_ready(conn)
        task = kb.claim_task(conn, task_id)
        with kb.write_txn(conn):
            kb._append_event(conn, task_id, "owner_admitted", {"session_id": "session-a"},
                             run_id=task.current_run_id)
    args = dict(run_id=task.current_run_id, profile="worker-a", session_id="session-a",
                request_id="office-message-replay", body="Please check the totals")
    first = post_worker_message(board, task_id, **args)
    assert first["status"] == "recorded"
    with connect_closing(board=board) as conn:
        assert accept_run_messages(conn, task_id, run_id=task.current_run_id,
                                   comment_ids=[first["comment_id"]]) == 1

    replay = post_worker_message(board, task_id, **args)
    assert replay == {"comment_id": first["comment_id"], "status": "accepted", "replayed": True}
    assert worker_messages(board, task_id, run_id=task.current_run_id, profile="worker-a")[0]["delivery"] == "accepted"
    with connect_closing(board=board) as conn:
        assert kb.block_task(conn, task_id, reason="finished run", expected_run_id=task.current_run_id)
    assert post_worker_message(board, task_id, **args) == replay


def test_comment_run_rejects_stale_attempt(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    monkeypatch.setenv("NARA_KANBAN_HOME", str(tmp_path))
    board = "office-stale-reply"
    kb.create_board(board)
    with connect_closing(board=board) as conn:
        task_id = kb.create_task(conn, title="Write report", assignee="worker-a", board=board)
        kb.recompute_ready(conn)
        task = kb.claim_task(conn, task_id)
        with pytest.raises(ValueError, match="stale comment run"):
            kb.add_comment(conn, task_id, "worker-a", "Wrong run", run_id=task.current_run_id + 1)
        assert kb.list_comments(conn, task_id) == []
