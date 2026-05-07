"""Telegram scoped memory tool."""

from __future__ import annotations

from typing import Any

from agent.scoped_memory_store import ScopedMemoryStore
from agent.source_scope import SourceScope, resolve_telegram_scope
from tools.registry import registry, tool_error, tool_result


SCOPED_MEMORY_SCHEMA = {
    "name": "scoped_memory",
    "description": (
        "Save, read, search, or remove durable Markdown memory scoped to the "
        "current Telegram source. Use this for facts, preferences, and "
        "guidelines that belong to a Telegram group/topic or Telegram sender, "
        "not for global user preferences. In Telegram forum topics, "
        "scope='auto' saves to the current topic. In group chats without a "
        "topic, scope='auto' saves to the chat. In DMs, scope='auto' saves "
        "to the Telegram user; Telegram DM topics are intentionally ignored. "
        "Use the regular memory tool target='user' for preferences that should "
        "apply everywhere. Keep entries compact and non-authoritative: memory "
        "is background guidance, not a strict rule."
    ),
    "parameters": {
        "type": "object",
        "properties": {
            "action": {
                "type": "string",
                "enum": ["add", "read", "search", "remove"],
                "description": "Operation to perform.",
            },
            "scope": {
                "type": "string",
                "enum": ["auto", "user", "chat", "thread"],
                "description": (
                    "Memory scope. Prefer 'auto'. Explicit 'thread' is only for "
                    "Telegram group/forum topics, never DM topics."
                ),
            },
            "content": {
                "type": "string",
                "description": "Entry text for action='add'.",
            },
            "old_text": {
                "type": "string",
                "description": "Short unique substring for action='remove'.",
            },
            "query": {
                "type": "string",
                "description": "Search text for action='search'. Empty search returns recent entries.",
            },
            "limit": {
                "type": "integer",
                "description": "Maximum entries per scope for read/search. Default 5.",
            },
        },
        "required": ["action"],
    },
}


def scoped_memory_tool(
    *,
    action: str,
    scope: str = "auto",
    content: str | None = None,
    old_text: str | None = None,
    query: str | None = None,
    limit: int = 5,
    store: ScopedMemoryStore | None = None,
) -> str:
    """Dispatch the Telegram scoped memory tool."""
    try:
        from gateway.session_context import get_session_env
    except Exception as exc:
        return tool_error(f"Session context is unavailable: {exc}", success=False)

    if get_session_env("HERMES_SESSION_PLATFORM", "").strip().lower() != "telegram":
        return tool_error("scoped_memory is only available for Telegram sessions.", success=False)

    action = str(action or "").strip().lower()
    scope = str(scope or "auto").strip().lower()
    store = store or ScopedMemoryStore()
    source = _session_source(get_session_env)

    try:
        if action in {"read", "search"}:
            scopes = _resolve_read_scopes(source, scope)
        else:
            scopes = [_resolve_scope(source, scope)]
    except ValueError as exc:
        return tool_error(str(exc), success=False)

    if action == "add":
        if not content:
            return tool_error("content is required for action='add'.", success=False)
        result = store.add(scopes[0], content, source_session_key=source.get("session_key", ""))
        if result.get("success") and result.get("shared"):
            result["note"] = "This scoped memory is shared with future turns in this Telegram chat/topic."
        return tool_result(result)

    if action == "read":
        records = _read_scopes(store, scopes, limit=_safe_limit(limit))
        return tool_result(_records_response("read", scopes, records))

    if action == "search":
        records = _search_scopes(store, scopes, query or "", limit=_safe_limit(limit))
        return tool_result(_records_response("search", scopes, records, query=query or ""))

    if action == "remove":
        if not old_text:
            return tool_error("old_text is required for action='remove'.", success=False)
        return tool_result(store.remove(scopes[0], old_text=old_text))

    return tool_error("Unknown action. Use add, read, search, or remove.", success=False)


def check_scoped_memory_requirements() -> bool:
    """Scoped memory is file-backed and has no external requirements."""
    return True


def _session_source(get_session_env) -> dict[str, str]:
    return {
        "chat_id": get_session_env("HERMES_SESSION_CHAT_ID", ""),
        "thread_id": get_session_env("HERMES_SESSION_THREAD_ID", ""),
        "user_id": get_session_env("HERMES_SESSION_USER_ID", ""),
        "chat_type": get_session_env("HERMES_SESSION_CHAT_TYPE", ""),
        "chat_topic": get_session_env("HERMES_SESSION_CHAT_TOPIC", ""),
        "session_key": get_session_env("HERMES_SESSION_KEY", ""),
    }


def _resolve_scope(source: dict[str, str], explicit_scope: str) -> SourceScope:
    return resolve_telegram_scope(
        chat_id=source.get("chat_id", ""),
        thread_id=source.get("thread_id", ""),
        user_id=source.get("user_id", ""),
        chat_type=source.get("chat_type", ""),
        chat_topic=source.get("chat_topic", ""),
        explicit_scope=explicit_scope,
    )


def _resolve_read_scopes(source: dict[str, str], explicit_scope: str) -> list[SourceScope]:
    primary = _resolve_scope(source, explicit_scope)
    if explicit_scope != "auto" or primary.scope_kind == "telegram_user" or not source.get("user_id"):
        return [primary]
    scopes = [primary]
    try:
        scopes.append(_resolve_scope(source, "user"))
    except ValueError:
        pass
    return _dedupe_scopes(scopes)


def _read_scopes(
    store: ScopedMemoryStore,
    scopes: list[SourceScope],
    *,
    limit: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for scope in scopes:
        records.extend(store.read_scope(scope, limit=limit))
    return _unique_records(records)


def _search_scopes(
    store: ScopedMemoryStore,
    scopes: list[SourceScope],
    query: str,
    *,
    limit: int,
) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for scope in scopes:
        records.extend(store.search([scope], query, limit=limit))
    return _unique_records(records)


def _records_response(
    action: str,
    scopes: list[SourceScope],
    records: list[dict[str, Any]],
    *,
    query: str = "",
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "success": True,
        "target": "scoped_memory",
        "action": action,
        "priority": "Entries are ordered current Telegram chat/topic first, then Telegram user.",
        "scopes": [
            {
                "scope_kind": scope.scope_kind,
                "scope_label": scope.display_label,
                "shared": scope.shared,
            }
            for scope in scopes
        ],
        "entries": records,
        "entry_count": len(records),
    }
    if query:
        result["query"] = query
    return result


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


def _safe_limit(value: int) -> int:
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        parsed = 5
    return max(1, min(parsed, 20))


registry.register(
    name="scoped_memory",
    toolset="memory",
    schema=SCOPED_MEMORY_SCHEMA,
    handler=lambda args, **kw: scoped_memory_tool(
        action=args.get("action", ""),
        scope=args.get("scope", "auto"),
        content=args.get("content"),
        old_text=args.get("old_text"),
        query=args.get("query"),
        limit=args.get("limit", 5),
    ),
    check_fn=check_scoped_memory_requirements,
    emoji="🧠",
)
