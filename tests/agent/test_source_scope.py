import pytest

from agent.source_scope import resolve_telegram_scope


def test_group_thread_auto_resolves_to_topic_scope():
    scope = resolve_telegram_scope(
        chat_id="-1001",
        thread_id="42",
        user_id="7",
        chat_type="group",
        chat_topic="learning",
        explicit_scope="auto",
    )

    assert scope.scope_kind == "telegram_thread"
    assert scope.scope_key == "telegram:thread:-1001:42"
    assert scope.shared is True
    assert "learning" in scope.display_label


def test_group_without_thread_auto_resolves_to_chat_scope():
    scope = resolve_telegram_scope(
        chat_id="-1001",
        user_id="7",
        chat_type="group",
        explicit_scope="auto",
    )

    assert scope.scope_kind == "telegram_chat"
    assert scope.scope_key == "telegram:chat:-1001"
    assert scope.shared is True


def test_dm_topic_auto_ignores_thread_and_resolves_to_user_scope():
    scope = resolve_telegram_scope(
        chat_id="123",
        thread_id="42",
        user_id="7",
        chat_type="dm",
        explicit_scope="auto",
    )

    assert scope.scope_kind == "telegram_user"
    assert scope.scope_key == "telegram:user:7"
    assert scope.shared is False


@pytest.mark.parametrize("chat_type", ["dm", "private"])
def test_explicit_thread_scope_rejects_dm_contexts(chat_type):
    with pytest.raises(ValueError, match="DM topics"):
        resolve_telegram_scope(
            chat_id="123",
            thread_id="42",
            user_id="7",
            chat_type=chat_type,
            explicit_scope="thread",
        )
