"""Markdown-backed scoped memory storage."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from hermes_constants import get_hermes_home
from tools.memory_tool import MemoryStore, _scan_memory_content

from agent.source_scope import SourceScope


class ScopedMemoryStore:
    """Small file-backed store for Telegram scoped memories."""

    def __init__(
        self,
        root_path: Path | None = None,
        *,
        max_entry_chars: int = 1000,
        max_entries_per_scope: int = 100,
    ) -> None:
        self.root_path = Path(root_path) if root_path is not None else (
            get_hermes_home() / "memories" / "scoped" / "telegram"
        )
        self.max_entry_chars = max_entry_chars
        self.max_entries_per_scope = max_entries_per_scope

    def add(self, scope: SourceScope, content: str, *, source_session_key: str = "") -> dict[str, Any]:
        content = (content or "").strip()
        if not content:
            return {"success": False, "error": "Content cannot be empty."}
        if len(content) > self.max_entry_chars:
            return {
                "success": False,
                "error": f"Entry is {len(content):,} chars; max is {self.max_entry_chars:,}.",
            }
        scan_error = _scan_memory_content(content)
        if scan_error:
            return {"success": False, "error": scan_error}

        path = self.path_for_scope(scope)
        with MemoryStore._file_lock(path):
            entries = self._read(path)
            if content in entries:
                return self._response(scope, path, entries, "Entry already exists (no duplicate added).")
            if len(entries) >= self.max_entries_per_scope:
                return {
                    "success": False,
                    "error": (
                        f"Scope already has {len(entries):,} entries; "
                        "remove or manually curate existing entries first."
                    ),
                    "entries": entries,
                    "scope_kind": scope.scope_kind,
                    "scope_label": scope.display_label,
                    "path": str(path),
                }
            entries.append(content)
            self._write(path, entries)
        return self._response(scope, path, entries, "Entry added.")

    def read_scope(self, scope: SourceScope, *, limit: int = 20) -> list[dict[str, Any]]:
        path = self.path_for_scope(scope)
        entries = self._read(path)
        return [self._record(scope, path, entry) for entry in list(reversed(entries))[: self._safe_limit(limit)]]

    def search(self, scopes: list[SourceScope], query: str, *, limit: int = 5) -> list[dict[str, Any]]:
        query = (query or "").strip().lower()
        records: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for scope in scopes:
            path = self.path_for_scope(scope)
            entries = list(reversed(self._read(path)))
            for entry in entries:
                if query and query not in entry.lower():
                    continue
                key = (str(path), entry)
                if key in seen:
                    continue
                seen.add(key)
                records.append(self._record(scope, path, entry))
                if len(records) >= self._safe_limit(limit):
                    return records
        return records

    def remove(self, scope: SourceScope, *, old_text: str) -> dict[str, Any]:
        old_text = (old_text or "").strip()
        if not old_text:
            return {"success": False, "error": "old_text cannot be empty."}
        path = self.path_for_scope(scope)
        with MemoryStore._file_lock(path):
            entries = self._read(path)
            matches = [(i, entry) for i, entry in enumerate(entries) if old_text in entry]
            if not matches:
                return {"success": False, "error": f"No entry matched '{old_text}'."}
            if len({entry for _, entry in matches}) > 1:
                return {
                    "success": False,
                    "error": f"Multiple entries matched '{old_text}'. Be more specific.",
                    "matches": [entry[:120] + ("..." if len(entry) > 120 else "") for _, entry in matches],
                }
            removed = entries.pop(matches[0][0])
            self._write(path, entries)
        result = self._response(scope, path, entries, "Entry removed.")
        result["removed"] = removed
        return result

    def path_for_scope(self, scope: SourceScope) -> Path:
        if scope.scope_kind == "telegram_user":
            if not scope.user_id:
                raise ValueError("telegram_user scope requires user_id")
            return self.root_path / "users" / self._segment(scope.user_id) / "MEMORY.md"
        if scope.scope_kind == "telegram_chat":
            if not scope.chat_id:
                raise ValueError("telegram_chat scope requires chat_id")
            return self.root_path / "chats" / self._segment(scope.chat_id) / "MEMORY.md"
        if scope.scope_kind == "telegram_thread":
            if not scope.chat_id or not scope.thread_id:
                raise ValueError("telegram_thread scope requires chat_id and thread_id")
            return (
                self.root_path
                / "chats"
                / self._segment(scope.chat_id)
                / "topics"
                / self._segment(scope.thread_id)
                / "MEMORY.md"
            )
        raise ValueError(f"Unsupported scope kind: {scope.scope_kind}")

    def _response(self, scope: SourceScope, path: Path, entries: list[str], message: str) -> dict[str, Any]:
        return {
            "success": True,
            "message": message,
            "target": "scoped_memory",
            "scope_kind": scope.scope_kind,
            "scope_label": scope.display_label,
            "shared": scope.shared,
            "path": str(path),
            "entries": entries,
            "entry_count": len(entries),
        }

    def _record(self, scope: SourceScope, path: Path, content: str) -> dict[str, Any]:
        updated_at = ""
        try:
            updated_at = str(path.stat().st_mtime)
        except OSError:
            pass
        return {
            "scope_kind": scope.scope_kind,
            "scope_label": scope.display_label,
            "shared": scope.shared,
            "path": str(path),
            "content": content,
            "updated_at": updated_at,
        }

    @staticmethod
    def _read(path: Path) -> list[str]:
        return MemoryStore._read_file(path)

    @staticmethod
    def _write(path: Path, entries: list[str]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        MemoryStore._write_file(path, entries)

    @staticmethod
    def _safe_limit(limit: int) -> int:
        try:
            value = int(limit)
        except (TypeError, ValueError):
            value = 5
        return max(1, min(value, 50))

    @staticmethod
    def _segment(value: str) -> str:
        raw = str(value or "").strip()
        safe = "".join(ch if ch.isalnum() or ch in "._-" else "_" for ch in raw)
        if safe and safe.strip("._-"):
            return safe[:120]
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
