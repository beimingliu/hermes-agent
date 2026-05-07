from agent.scoped_memory_recall import build_telegram_scoped_memory_context
from agent.scoped_memory_store import ScopedMemoryStore
from agent.source_scope import resolve_telegram_scope
from gateway.session_context import clear_session_vars, set_session_vars


def test_recall_returns_topic_then_user_memory(tmp_path):
    store = ScopedMemoryStore(root_path=tmp_path)
    thread_scope = resolve_telegram_scope(
        chat_id="-1001",
        thread_id="42",
        user_id="7",
        chat_type="group",
        chat_topic="learning",
        explicit_scope="auto",
    )
    user_scope = resolve_telegram_scope(user_id="7", explicit_scope="user")
    store.add(user_scope, "User prefers concise answers.")
    store.add(thread_scope, "Learning topic uses Socratic prompts.")

    tokens = set_session_vars(
        platform="telegram",
        chat_id="-1001",
        chat_type="group",
        chat_topic="learning",
        thread_id="42",
        user_id="7",
    )
    try:
        context = build_telegram_scoped_memory_context("", store=store)
    finally:
        clear_session_vars(tokens)

    assert "current Telegram chat/topic memory wins" in context
    topic_idx = context.index("Learning topic uses Socratic prompts.")
    user_idx = context.index("User prefers concise answers.")
    assert topic_idx < user_idx
    assert "[topic; shared]" in context
    assert "[user; user]" in context
