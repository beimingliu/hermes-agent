"""Resolve gateway source metadata into scoped-memory scopes."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class SourceScope:
    platform: str
    scope_kind: str
    scope_key: str
    chat_id: str = ""
    thread_id: str = ""
    user_id: str = ""
    chat_type: str = ""
    chat_topic: str = ""
    display_label: str = ""
    shared: bool = False


def resolve_telegram_scope(
    *,
    chat_id: str = "",
    thread_id: str = "",
    user_id: str = "",
    chat_type: str = "",
    chat_topic: str = "",
    explicit_scope: str = "auto",
) -> SourceScope:
    """Resolve Telegram source metadata into a user/chat/thread scope."""
    chat_id = str(chat_id or "").strip()
    thread_id = str(thread_id or "").strip()
    user_id = str(user_id or "").strip()
    chat_type = str(chat_type or "").strip().lower()
    chat_topic = str(chat_topic or "").strip()
    explicit_scope = str(explicit_scope or "auto").strip().lower()

    if explicit_scope not in {"auto", "user", "chat", "thread"}:
        raise ValueError("scope must be one of: auto, user, chat, thread")

    if explicit_scope == "user":
        return _user_scope(user_id=user_id, chat_type=chat_type, chat_topic=chat_topic)
    if explicit_scope == "chat":
        return _chat_scope(chat_id=chat_id, chat_type=chat_type, chat_topic=chat_topic)
    if explicit_scope == "thread":
        if chat_type in {"dm", "private"}:
            raise ValueError("Telegram DM topics are not scoped memory topics in v1.")
        return _thread_scope(chat_id=chat_id, thread_id=thread_id, chat_type=chat_type, chat_topic=chat_topic)

    if chat_type in {"group", "forum"} and thread_id:
        return _thread_scope(chat_id=chat_id, thread_id=thread_id, chat_type=chat_type, chat_topic=chat_topic)
    if chat_type in {"group", "channel", "forum"}:
        return _chat_scope(chat_id=chat_id, chat_type=chat_type, chat_topic=chat_topic)
    return _user_scope(user_id=user_id, chat_type=chat_type, chat_topic=chat_topic)


def _user_scope(*, user_id: str, chat_type: str, chat_topic: str) -> SourceScope:
    if not user_id:
        raise ValueError("user scope requires user_id")
    return SourceScope(
        platform="telegram",
        scope_kind="telegram_user",
        scope_key=f"telegram:user:{user_id}",
        user_id=user_id,
        chat_type=chat_type,
        chat_topic=chat_topic,
        display_label=f"Telegram user {user_id}",
        shared=False,
    )


def _chat_scope(*, chat_id: str, chat_type: str, chat_topic: str) -> SourceScope:
    if not chat_id:
        raise ValueError("chat scope requires chat_id")
    return SourceScope(
        platform="telegram",
        scope_kind="telegram_chat",
        scope_key=f"telegram:chat:{chat_id}",
        chat_id=chat_id,
        chat_type=chat_type,
        chat_topic=chat_topic,
        display_label=f"Telegram chat {chat_id}",
        shared=True,
    )


def _thread_scope(*, chat_id: str, thread_id: str, chat_type: str, chat_topic: str) -> SourceScope:
    if not chat_id or not thread_id:
        raise ValueError("thread scope requires chat_id and thread_id")
    label = f"Telegram topic {thread_id}"
    if chat_topic:
        label = f"{label} ({chat_topic})"
    return SourceScope(
        platform="telegram",
        scope_kind="telegram_thread",
        scope_key=f"telegram:thread:{chat_id}:{thread_id}",
        chat_id=chat_id,
        thread_id=thread_id,
        chat_type=chat_type,
        chat_topic=chat_topic,
        display_label=label,
        shared=True,
    )
