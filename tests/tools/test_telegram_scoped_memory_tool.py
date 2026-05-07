import json

from agent.scoped_memory_store import ScopedMemoryStore
from gateway.session_context import clear_session_vars, set_session_vars
from tools.telegram_scoped_memory_tool import scoped_memory_tool


def _decode(result: str) -> dict:
    return json.loads(result)


def test_tool_rejects_non_telegram_session(tmp_path):
    store = ScopedMemoryStore(root_path=tmp_path)
    tokens = set_session_vars(platform="local")
    try:
        result = _decode(scoped_memory_tool(action="read", store=store))
    finally:
        clear_session_vars(tokens)

    assert result["success"] is False
    assert "Telegram" in result["error"]


def test_auto_topic_add_and_read_includes_user_scope(tmp_path):
    store = ScopedMemoryStore(root_path=tmp_path)
    tokens = set_session_vars(
        platform="telegram",
        chat_id="-1001",
        chat_type="group",
        chat_topic="learning",
        thread_id="42",
        user_id="7",
    )
    try:
        added = _decode(
            scoped_memory_tool(
                action="add",
                content="Learning topic prefers worked examples.",
                store=store,
            )
        )
        user_added = _decode(
            scoped_memory_tool(
                action="add",
                scope="user",
                content="User likes concise formatting.",
                store=store,
            )
        )
        read = _decode(scoped_memory_tool(action="read", store=store))
    finally:
        clear_session_vars(tokens)

    assert added["success"] is True
    assert added["scope_kind"] == "telegram_thread"
    assert user_added["scope_kind"] == "telegram_user"
    assert [entry["scope_kind"] for entry in read["entries"]] == [
        "telegram_thread",
        "telegram_user",
    ]


def test_dm_topic_auto_adds_to_user_scope_and_rejects_explicit_thread(tmp_path):
    store = ScopedMemoryStore(root_path=tmp_path)
    tokens = set_session_vars(
        platform="telegram",
        chat_id="123",
        chat_type="dm",
        thread_id="42",
        user_id="7",
    )
    try:
        added = _decode(
            scoped_memory_tool(
                action="add",
                content="DM preference should stay user scoped.",
                store=store,
            )
        )
        rejected = _decode(
            scoped_memory_tool(
                action="read",
                scope="thread",
                store=store,
            )
        )
    finally:
        clear_session_vars(tokens)

    assert added["success"] is True
    assert added["scope_kind"] == "telegram_user"
    assert rejected["success"] is False
    assert "DM topics" in rejected["error"]
