"""Build ephemeral scoped-memory context for Telegram turns."""

from __future__ import annotations

from typing import Any

from agent.scoped_memory_store import ScopedMemoryStore
from agent.source_scope import SourceScope, resolve_telegram_scope


def build_telegram_scoped_memory_context(
    query: str,
    *,
    max_entries: int = 5,
    store: ScopedMemoryStore | None = None,
) -> str:
    """Return compact Telegram scoped memories relevant to the current turn."""
    try:
        from gateway.session_context import get_session_env
    except Exception:
        return ""

    if get_session_env("HERMES_SESSION_PLATFORM", "").strip().lower() != "telegram":
        return ""

    store = store or ScopedMemoryStore()
    try:
        scopes = _auto_scopes_from_session(get_session_env)
    except ValueError:
        return ""
    if not scopes:
        return ""

    limit = _safe_limit(max_entries)
    records = _unique_records(_search_scopes(store, scopes, query, limit=limit))
    if not records:
        records = _unique_records(_recent_scopes(store, scopes, limit=min(3, limit)))
    records = records[:limit]
    if not records:
        return ""

    lines = [
        "Relevant Telegram scoped memories for this turn "
        "(background only; current user instructions override this):",
        "Priority: when scoped and user memories conflict, the current Telegram "
        "chat/topic memory wins.",
    ]
    for record in records:
        scope = _scope_label(record)
        visibility = "shared" if record.get("shared") else "user"
        content = str(record.get("content") or "").strip()
        if content:
            lines.append(f"- [{scope}; {visibility}] {content}")
    return "\n".join(lines) if len(lines) > 2 else ""


def _auto_scopes_from_session(get_session_env) -> list[SourceScope]:
    chat_id = get_session_env("HERMES_SESSION_CHAT_ID", "")
    thread_id = get_session_env("HERMES_SESSION_THREAD_ID", "")
    user_id = get_session_env("HERMES_SESSION_USER_ID", "")
    chat_type = get_session_env("HERMES_SESSION_CHAT_TYPE", "")
    chat_topic = get_session_env("HERMES_SESSION_CHAT_TOPIC", "")

    primary = resolve_telegram_scope(
        chat_id=chat_id,
        thread_id=thread_id,
        user_id=user_id,
        chat_type=chat_type,
        chat_topic=chat_topic,
        explicit_scope="auto",
    )
    scopes = [primary]
    if primary.scope_kind != "telegram_user" and user_id:
        try:
            scopes.append(
                resolve_telegram_scope(
                    user_id=user_id,
                    chat_type=chat_type,
                    chat_topic=chat_topic,
                    explicit_scope="user",
                )
            )
        except ValueError:
            pass
    return _dedupe_scopes(scopes)


def _search_scopes(
    store: ScopedMemoryStore,
    scopes: list[SourceScope],
    query: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for scope in scopes:
        records.extend(store.search([scope], query or "", limit=limit))
    return records


def _recent_scopes(
    store: ScopedMemoryStore,
    scopes: list[SourceScope],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for scope in scopes:
        records.extend(store.read_scope(scope, limit=limit))
    return records


def _dedupe_scopes(scopes: list[SourceScope]) -> list[SourceScope]:
    deduped: list[SourceScope] = []
    seen: set[str] = set()
    for scope in scopes:
        if scope.scope_key in seen:
            continue
        seen.add(scope.scope_key)
        deduped.append(scope)
    return deduped


def _unique_records(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    deduped: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for record in records:
        key = (str(record.get("path") or ""), str(record.get("content") or ""))
        if key in seen:
            continue
        seen.add(key)
        deduped.append(record)
    return deduped


def _scope_label(record: dict[str, Any]) -> str:
    kind = record.get("scope_kind")
    if kind == "telegram_thread":
        return "topic"
    if kind == "telegram_chat":
        return "chat"
    if kind == "telegram_user":
        return "user"
    return str(kind or "scope")


def _safe_limit(value: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = 5
    return max(1, min(parsed, 10))
