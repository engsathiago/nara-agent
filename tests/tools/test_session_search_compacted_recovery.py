"""Recover a removed detail through the installed history tool after reopening SQLite."""

import json

from nara_state import SessionDB
from tools.registry import registry
from tools.session_search_tool import SESSION_SEARCH_SCHEMA


def test_recovers_original_tool_output_in_pages_after_repeated_compaction(tmp_path, monkeypatch):
    monkeypatch.setenv("NARA_HOME", str(tmp_path))
    session_id = "mission-recovery"
    marker = "quartz-keystone"
    detail = "O lote correto é VIOLETA-93."
    original = f"{marker}\n" + "á" * 8700 + f"\n\x1b[32m{detail}\x1b[0m"

    db = SessionDB(tmp_path / "state.db")
    try:
        db.create_session(session_id, source="cli")
        original_id = db.append_message(
            session_id, role="tool", tool_name="terminal", tool_call_id="inspect-lot", content=original,
        )
        for window in range(3):
            db.append_message(session_id, role="user", content=f"Continue mission phase {window}.")
            db.archive_and_compact(session_id, [{"role": "assistant", "content": f"Phase {window} complete."}])
        assert detail not in str(db.get_messages(session_id))
    finally:
        db.close()

    def search(**args):
        return json.loads(registry.dispatch(SESSION_SEARCH_SCHEMA["name"], args, current_session_id=session_id))

    found = search(query=f'"{marker}"', role_filter="tool")["results"][0]
    assert found["match_message_id"] == original_id
    assert detail not in str(found)

    pages = []
    offset = 0
    for _ in range(3):
        result = search(session_id=found["session_id"], around_message_id=original_id, content_offset=offset)
        assert result["success"]
        assert result["original_content_chars"] == len(original)
        assert len(result["messages"]) == 1
        message = result["messages"][0]
        assert message["id"] == original_id
        assert message["tool_call_id"] == "inspect-lot"
        assert len(message["content"]) <= 4000
        pages.append(message["content"])
        offset = result["next_content_offset"]
    assert offset is None
    assert "".join(pages) == original

    assert not search(content_offset=0)["success"]
    assert not search(session_id=session_id, around_message_id=original_id, content_offset=-1)["success"]
