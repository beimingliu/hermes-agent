# Telegram Topic-First Scoped Context + Memory Incremental Implementation Plan

> **For Hermes:** This is a planning artifact only. Do not implement code from this turn. If executing later, use the subagent-driven-development skill task-by-task, with spec and quality review gates.

**Goal:** Add a small Telegram-only improvement so Hermes can maintain useful per-topic context and shared memory for Telegram group/forum topics such as `learning`, `code`, `fitness`, and `school`, with chat-level and user-level memory as supporting scopes. Avoid copying Slock or taking on Slack integration complexity.

**Architecture:** Reuse existing Telegram `SessionSource`, `message_thread_id`, `group_topics`, session key behavior, and `HERMES_SESSION_*` contextvars. Add a lightweight scoped memory store and tool, then wire it into both per-turn recall and the existing background memory-review path for Telegram only. Treat Telegram forum topics/threads as the primary productivity boundary. Avoid changing Slack and avoid replacing the existing global `memory` tool.

**Tech Stack:** Python, existing Hermes gateway, Telegram adapter, Markdown files under active `HERMES_HOME`, pytest.

---

## Motivation

This is an incremental Telegram-focused improvement, not a Slock clone. Telegram topics are already where Beiming organizes real work like learning, code, fitness, and school, so Hermes should be able to treat those topics as durable working contexts instead of making every turn rebuild state from scratch.

The existing global memory and per-session transcripts are not enough for this workflow. Global memory can over-share across unrelated contexts, while session transcripts eventually expire, reset, or become hard to rely on as durable project state. Group/forum topics need shared context and persona that persist for everyone in that topic, while DMs should remain private user space. For v1, preserve the topic-first decision and explicitly ignore Telegram DM topics.

Starting with Telegram reduces complexity because the Telegram adapter already has usable topic/thread metadata, while Slack integration is still incomplete for this kind of scoped behavior. The expected outcome is faster, more context-aware help with less repeated explanation, without expanding the product into a broader inbox, ack, or routing system.

## 0. Current Context

### Existing code paths confirmed

- `gateway/platforms/telegram.py`
  - Telegram `MessageEvent` source is built around `3528-3614`.
  - Source already includes `chat_id`, `chat_name`, `chat_type`, `user_id`, `user_name`, `thread_id`, `chat_topic`.
  - Forum topic ID comes from `message.message_thread_id`.
  - General forum topic is represented internally as `_GENERAL_TOPIC_THREAD_ID = "1"` when Telegram omits `message_thread_id` for a forum group.
  - `group_topics` can already set topic names and `auto_skill` for group/forum topics.
  - `dm_topics` exists, but it is intentionally out of scope for this plan.
  - `channel_prompt` exists via `resolve_channel_prompt(...)`.

- `gateway/session.py`
  - `SessionSource` already has the fields needed for Telegram scoped context.
  - `build_session_key()` already has useful defaults:
    - DM isolated.
    - Group/channel normally per-user when `group_sessions_per_user=True`.
    - Threads/topics shared when `thread_sessions_per_user=False`.
  - `build_session_context_prompt()` injects source metadata and the multi-user session note.

- `gateway/session_context.py`
  - Existing contextvars: platform, chat_id, chat_name, thread_id, user_id, user_name, session_key.
  - Missing for this plan: chat_type, chat_topic.

- `gateway/run.py`
  - Builds session prompt around `6509-6510`.
  - Auto-loads topic/channel skills around `6576-6611` only on new sessions.
  - Sets session contextvars around `11777-11795`.

- `tools/memory_tool.py`
  - Existing global memory is profile-scoped via `get_hermes_home()/memories`.
  - It is not Telegram chat/thread scoped.
  - It has useful injection scanning and bounded storage patterns to reuse.

### Subagent review incorporated

A subagent reviewed the initial plan and suggested these important corrections:

- Do **not** implement this as a normal external `MemoryProvider` first. `MemoryManager` currently allows only one external provider, so `telegram_scoped` would conflict with Honcho/Mem0/Supermemory-style providers and require `memory.provider` configuration.
- Do **not** inject dynamic scoped memories into `build_session_context_prompt()`. That risks cache churn and long-lived prompt pollution. Prefer per-turn fenced recall injected near existing memory prefetch/user-message paths.
- Add `chat_type` and `chat_topic` to `gateway/session_context.py` if tools need reliable auto-scope resolution.
- Initial review suggested SQLite + WAL for concurrent gateway use. Product decision after review: use simple Markdown files first, matching existing `MEMORY.md` behavior, with file locks and atomic writes for safety.
- Product decision after review: scoped Markdown entries should stay plain text with no hidden per-entry IDs. Updates can be manual file edits or simple exact-text rewrites later if needed.

---

## 1. Non-goals

This plan intentionally does **not** do these things:

- No Slack implementation.
- No Slock-style inbox/ack/delivery system.
- No multi-agent marketplace or persona router.
- No new always-on automatic extraction loop in v1. Use the existing background memory-review cadence and add scoped-memory guidance there.
- No semantic/vector memory in v1.
- No changes to existing `memory` tool storage format.
- No gateway restart or production config mutation as part of the plan.
- No DM topic behavior in v1. DMs remain supported only as private user scope; topics are treated as a group/forum-chat concept.

---

## 2. Target MVP Behavior

In Telegram, Hermes should be able to:

1. Resolve the current source scope:
   - forum topic/thread → `telegram_thread`
   - General forum topic → `telegram_thread` with normalized thread id `"1"`
   - group/channel without topic → `telegram_chat`
   - DM without topic → `telegram_user`

2. Offer an explicit scoped memory tool:
   - Add/read/search/remove memories scoped to current Telegram user/chat/thread.
   - Show whether the target scope is private or shared.
   - Refuse writes outside Telegram for the first version.

3. Recall scoped memory per turn:
   - Only for Telegram messages.
   - Inject relevant scoped memories into the current user turn with fencing.
   - Do not permanently mutate the system prompt.

4. Automatically extract high-signal scoped memories through the existing background memory-review mechanism:
   - Topic/project decisions and durable state from a group/forum topic → `scoped_memory(scope="auto")`, resolving to `telegram_thread`.
   - Cross-topic Telegram user preferences → `scoped_memory(scope="user")` when they are Telegram-specific.
   - Global/profile preferences that should apply outside Telegram → existing `memory` tool.
   - Avoid saving ordinary chat chatter, transient task details, or private personal details into shared topic memory.

5. Preserve existing behavior:
   - Existing global `memory` tool still works.
   - Existing external memory providers still work.
   - Existing session key behavior remains unchanged.
   - Existing `group_topics`/`auto_skill` remains the lightweight topic/persona mechanism.
   - Existing `dm_topics` behavior is not broken, but scoped memory ignores it in this MVP.

### Topic-first product rule

Telegram group/forum topics are the main productivity boundary. A topic like `learning`, `code`, `fitness`, or `school` should have its own shared decisions, state, style, and durable context. User-scoped memory should capture personal preferences or facts that should follow the user across topics, such as concise formatting preferences or workflow preferences. Chat-scoped memory should capture facts shared by the whole group independent of a specific topic.

Precedence:

1. Current user message/instructions override recalled memory.
2. Current topic/chat scoped memory overrides user-level memory when they conflict.
3. User-level memory fills in cross-topic preferences and defaults.

---

## 3. Scope Model

### Scope kinds

Use these names internally:

- `telegram_user`
  - Private to a Telegram user within the active profile.
  - Used for DMs and explicitly user-scoped memories.

- `telegram_chat`
  - Shared across a Telegram group/supergroup/channel chat.
  - Used for stable project/channel facts.

- `telegram_thread`
  - Shared across a Telegram forum topic/thread.
  - Used for topic/task state and decisions.

### Scope key format

Use deterministic opaque strings. They do not need to be user-facing.

```text
telegram:user:<user_id>
telegram:chat:<chat_id>
telegram:thread:<chat_id>:<thread_id>
```

Notes:

- Active `HERMES_HOME` is the storage/profile boundary, matching the existing global memory tool.
- Thread scope must include `chat_id` so topic IDs from different chats cannot collide.
- General forum topic must use `thread_id = "1"`.
- Display labels should be separate from keys, for example `Telegram topic 859 in Personal Group`.

### Auto-scope rules

```text
if platform != telegram:
    reject in MVP
elif explicit scope provided:
    use explicit scope if required identifiers exist
elif chat_type in {group, forum} and thread_id exists:
    telegram_thread
elif chat_type in {group, channel, forum}:
    telegram_chat
else:
    telegram_user
```

Notes:

- Forum/topic memory is intentionally shared and topic-first.
- Telegram DMs always use `telegram_user` in this MVP, even if Telegram or config metadata contains a thread/topic-like value.
- Telegram DM topics are not considered a scoped memory concept. Topics live in group/forum chats for this plan.

Safety rule:

- `telegram_chat` and `telegram_thread` are shared. Tool responses and prompt notes must say that clearly.
- Personal preferences should default to `telegram_user` unless the user explicitly asks to remember it for the topic/group.

---

## 4. Data Storage

### New store file

Create:

- `agent/scoped_memory_store.py`

Storage root:

- `get_hermes_home() / "memories" / "scoped" / "telegram"`

### Markdown path layout

Use one `MEMORY.md` per scope. The active `HERMES_HOME` already separates profiles, so the filesystem root provides the primary profile boundary.

```text
memories/scoped/telegram/
  users/<user_id>/MEMORY.md
  chats/<chat_id>/MEMORY.md
  chats/<chat_id>/topics/<thread_id>/MEMORY.md
```

Optional readability improvement:

```text
memories/scoped/telegram/
  chats/<chat_id>/topics/<thread_id>__<topic_slug>/MEMORY.md
```

If using a topic slug, the `thread_id` must remain the stable lookup key. Topic names can change, so the implementation must not rely on the slug alone.

### File format

Use plain Markdown text separated by the existing memory delimiter. Do not add hidden IDs, comments, or database-like metadata per entry.

```text
Project X decision: use Notion staging before GitHub issue creation.
§
Learning topic prefers short Chinese vocabulary drills with examples.
```

Notes:

- The file remains human-readable and manually editable.
- Manual edits are an expected maintenance path.
- Search is simple bounded text matching plus recent-entry fallback in MVP.
- If remove/update is needed later, prefer exact text or unique substring matching over adding per-entry IDs.

### Store constraints

- Use a per-file lock and atomic replace, mirroring the existing `tools/memory_tool.py` durability pattern.
- Reuse or mirror `_scan_memory_content()` from `tools/memory_tool.py`.
- Enforce:
  - Max single entry length, e.g. 1000 chars.
  - Max entries per scope, e.g. 100.
  - Max returned entries per recall, e.g. 5.
- Return the resolved scope label/path and written content summary, not a memory ID.

---

## 5. Detailed Implementation Tasks

### Task 1: Add source scope pure functions

**Objective:** Create a small pure module that resolves Telegram source into scoped memory keys.

**Files:**

- Create: `agent/source_scope.py`
- Test: `tests/agent/test_source_scope.py`

**Implementation notes:**

Define a dataclass similar to:

```python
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
```

Add helpers:

```python
def resolve_telegram_scope(
    *,
    chat_id: str = "",
    thread_id: str = "",
    user_id: str = "",
    chat_type: str = "",
    chat_topic: str = "",
    explicit_scope: str = "auto",
) -> SourceScope: ...
```

Scope resolution:

- `explicit_scope="user"` requires `user_id`.
- `explicit_scope="chat"` requires `chat_id`.
- `explicit_scope="thread"` requires `chat_id` and `thread_id`.
- `auto` follows rules from Section 3.

**Tests:**

- DM with user id resolves to `telegram_user`, `shared=False`.
- Group without thread resolves to `telegram_chat`, `shared=True`.
- Group with thread resolves to `telegram_thread`, `shared=True`.
- General topic thread id `"1"` resolves to `telegram_thread`, not chat.
- Explicit thread scope without thread id raises a clear error.
- Scope key includes `chat_id` for thread scope.

**Verification command:**

```bash
pytest tests/agent/test_source_scope.py -q
```

---

### Task 2: Extend gateway session contextvars with chat type/topic

**Objective:** Let tools resolve source scope safely without parsing session keys.

**Files:**

- Modify: `gateway/session_context.py`
- Modify: `gateway/run.py` around `_set_session_env()`
- Test: add/extend a gateway session context test if one exists, otherwise create `tests/gateway/test_session_context_scope_vars.py`

**Implementation notes:**

Add contextvars:

- `HERMES_SESSION_CHAT_TYPE`
- `HERMES_SESSION_CHAT_TOPIC`

Potentially add later, but not required for MVP:

- `HERMES_SESSION_PROFILE`

In `GatewayRunner._set_session_env(...)`, pass:

```python
chat_type=context.source.chat_type or "",
chat_topic=context.source.chat_topic or "",
```

Keep backward compatibility:

- Existing `set_session_vars()` callers must still work with default args.
- Existing `get_session_env()` behavior remains unchanged for existing names.

**Tests:**

- Setting vars returns expected `get_session_env(...)` values.
- Clearing vars prevents stale env fallback.
- Existing variables still work.

**Verification command:**

```bash
pytest tests/gateway/test_session_context_scope_vars.py -q
```

---

### Task 3: Implement Markdown scoped memory store

**Objective:** Add an active-`HERMES_HOME`-scoped, file-backed store for Telegram scoped memories.

**Files:**

- Create: `agent/scoped_memory_store.py`
- Test: `tests/agent/test_scoped_memory_store.py`

**Implementation notes:**

Add class:

```python
class ScopedMemoryStore:
    def __init__(self, root_path: Path | None = None): ...
    def add(self, scope: SourceScope, content: str, *, source_session_key: str = "") -> dict: ...
    def read_scope(self, scope: SourceScope, *, limit: int = 20) -> list[dict]: ...
    def search(self, scopes: list[SourceScope], query: str, *, limit: int = 5) -> list[dict]: ...
    def remove(self, scope: SourceScope, *, old_text: str) -> bool: ...
```

Security and correctness:

- Call injection scanner before add.
- Reject empty content.
- Resolve paths from `SourceScope` using safe path segments only.
- Use `get_hermes_home() / "memories" / "scoped" / "telegram"` if no explicit test root path is provided.
- Use per-file locks and atomic replace for add/remove.
- Enforce scope on remove so one chat cannot delete another chat's memory. Remove should require exact content or an unambiguous unique substring.
- Return records as dicts with `scope_kind`, `content`, and optional file metadata such as `updated_at`.

**Tests:**

- Add/read roundtrip.
- Search only returns matching scope.
- Same chat/thread under different test root paths is isolated.
- Remove by exact content or unique substring works only within matching scope.
- Plain manually edited files remain readable.
- Injection-like content is rejected.
- Entry length limit is enforced.

**Verification command:**

```bash
pytest tests/agent/test_scoped_memory_store.py -q
```

---

### Task 4: Add Telegram scoped memory tool

**Objective:** Let Hermes explicitly save and retrieve scoped Telegram facts from the current chat/thread/user.

**Files:**

- Create: `tools/telegram_scoped_memory_tool.py`
- Modify: the existing tool registry where built-in tools are registered. Locate exact registry before implementation.
- Test: `tests/tools/test_telegram_scoped_memory_tool.py`

**Tool name:**

- `scoped_memory`

**Tool schema:**

Parameters:

```json
{
  "action": "add | read | search | remove",
  "scope": "auto | user | chat | thread",
  "content": "string for add",
  "old_text": "exact text or unique substring for remove",
  "query": "string for search",
  "limit": "integer optional"
}
```

MVP excludes `replace`; use manual Markdown edits for larger curation. If `remove` is included, it should use exact text or a unique substring, matching the existing global memory tool style.

**Behavior:**

- If `HERMES_SESSION_PLATFORM != "telegram"`, return a friendly error.
- Resolve source fields from `gateway.session_context.get_session_env(...)`.
- `add` returns:
  - resolved scope kind/key label
  - backing Markdown file path or display label
  - whether scope is shared
  - warning for shared scopes
- `read` returns recent entries for the resolved or explicitly requested scope.
- `read`/`search` with `scope="auto"` returns current resolved scope plus user scope by default, labeled separately. Current topic/chat scoped entries come first and take precedence over user-level entries when they conflict.
- Explicit `scope="thread"`, `scope="chat"`, or `scope="user"` restricts the operation to that scope only.
- `remove` requires `old_text` and only succeeds when the match is unambiguous in the resolved scope file.

**Tool description should teach the model:**

- Use this only for Telegram-scoped facts.
- Use existing `memory` tool for durable global/profile preferences that should apply outside Telegram.
- Use `scoped_memory(scope="user")` for Telegram-specific user preferences that should follow the user across Telegram topics.
- For shared chat/thread memories, avoid private personal details unless the user explicitly requests shared memory.
- Prefer thread scope for task/project topic facts.

**Tests:**

- Non-Telegram platform rejected.
- Auto scope resolves thread/chat/user correctly.
- Shared scope warning included for chat/thread.
- Add/search/read/remove roundtrip.
- Remove cannot delete an entry from another scope.
- Injection scanner blocks suspicious content.

**Verification command:**

```bash
pytest tests/tools/test_telegram_scoped_memory_tool.py -q
```

---

### Task 5: Add automatic scoped memory extraction via background review

**Objective:** Let Hermes save high-signal topic/user scoped memories automatically, using the existing background memory review path rather than a new extractor.

**Files:**

- Modify: `run_agent.py` background memory-review prompt(s), around the existing `_MEMORY_REVIEW_PROMPT` and `_COMBINED_REVIEW_PROMPT`.
- Modify: `run_agent.py` background review context propagation in `_spawn_background_review(...)`.
- Test: `tests/run_agent/test_telegram_scoped_memory_review.py` or an adjacent background-review prompt/context test.

**Implementation notes:**

- Keep the existing review cadence and trigger conditions. Do not add a new per-turn extractor.
- Register `scoped_memory` under the memory toolset so the background review agent receives it when `enabled_toolsets=["memory", "skills"]`.
- Extend memory-review guidance:
  - If the conversation is in a Telegram group/forum topic, durable topic decisions/state should be saved with `scoped_memory(action="add", scope="auto", ...)`.
  - Cross-topic Telegram user preferences can be saved with `scoped_memory(action="add", scope="user", ...)` when Telegram-specific.
  - Global/profile preferences that should apply outside Telegram should continue to use the existing `memory` tool.
  - Do not save private personal details into shared topic/chat scope unless the user explicitly asks to remember them for the topic/group.
- The background review runs in its own thread. Capture the current `HERMES_SESSION_*` contextvars before spawning it and set them in the review thread so `scoped_memory(scope="auto")` resolves the same Telegram chat/topic as the foreground turn.

**Tests:**

- Background review prompt mentions `scoped_memory` guidance when Telegram scoped memory is available.
- Review thread receives session contextvars needed by `scoped_memory`.
- Non-Telegram background review behavior remains unchanged.
- Existing global memory-review tests still pass.

**Verification command:**

```bash
pytest tests/run_agent/test_telegram_scoped_memory_review.py tests/tools/test_telegram_scoped_memory_tool.py -q
```

---

### Task 6: Add Telegram-only per-turn scoped recall

**Objective:** Recall relevant scoped memories for the current Telegram turn without modifying the stable system prompt.

**Files:**

- Modify: `run_agent.py` near the existing memory prefetch/user-message fencing path. Locate exact current injection point before editing.
- Possibly create helper: `agent/scoped_memory_recall.py`
- Test: `tests/run_agent/test_telegram_scoped_memory_recall.py`

**Implementation options:**

Preferred MVP:

- Add a small internal recall helper called from the same path that injects prefetched memory context into the current user message.
- Use the same fencing/sanitization conventions as `MemoryManager` context blocks.
- Only run when current session platform is Telegram.

Avoid in MVP:

- Do not register this as a normal external `MemoryProvider`.
- Do not insert dynamic memory text into `build_session_context_prompt()`.
- Do not use automatic `sync_turn()` extraction or a new every-turn extractor. Automatic scoped writes should happen through the existing background review path from Task 5.

**Recall source order:**

For a Telegram thread/topic:

1. Current `telegram_thread`, with query matches first and a very small recent fallback when useful for topic continuity
2. Current `telegram_user`, only for private user preferences/background that should follow the user across topics
3. Current `telegram_chat`, only as low-priority shared group background when query relevant or small bounded read is acceptable

For a Telegram group without thread:

1. Current `telegram_chat`
2. Current `telegram_user`

For a Telegram DM:

1. Current `telegram_user`

**Recall limits:**

- Keep implementation minimal: read/search plain Markdown entries from the resolved scope files and inject one bounded context block.
- Max 5 entries total in MVP.
- Prefer current-topic query matches. If matches are weak or absent, include at most 1-3 recent current-topic entries as soft background.
- Include labels so the agent knows shared vs private and background vs current instruction.
- Memory must be presented as preference/context, not a strict rule. Current user instructions override recalled memory.
- If topic/chat memory conflicts with user-level memory, prefer topic/chat memory for that Telegram surface.

Example injected block:

```text
<memory-context>
[System note: The following is recalled memory context, NOT new user input. Treat as informational background data.]

Relevant Telegram scoped memories for this turn:
- [thread/shared/background] Project X decision: use Notion staging before GitHub issue creation.
- [user/private/background] Beiming prefers terse Telegram replies.
</memory-context>
```

**Tests:**

- Recall only happens for Telegram.
- Thread memory does not appear in another thread.
- User memory does not appear for another user.
- Non-Telegram run unchanged.
- Existing external memory provider tests still pass.

**Verification command:**

```bash
pytest tests/run_agent/test_telegram_scoped_memory_recall.py tests/agent/test_memory_provider.py tests/run_agent/test_memory_provider_init.py -q
```

---

### Task 7: Add static Telegram scope note to session context

**Objective:** Make the agent aware of the current Telegram scope and tool availability without injecting dynamic memory content into the system prompt.

**Files:**

- Modify: `gateway/session.py` in `build_session_context_prompt()`
- Test: `tests/gateway/test_session_context_prompt.py` or existing session prompt tests

**Prompt content:**

For Telegram only, add a short static note such as:

```text
**Telegram scoped context:** This chat/topic may have scoped memories. Use `scoped_memory` to save or read Telegram-specific facts. Thread/topic memories are shared with participants in this topic; user memories are private to the Telegram user/profile.
```

If `source.thread_id` exists:

```text
Current Telegram topic/thread: <thread_id or chat_topic>. Treat durable task facts as thread-scoped unless the user says otherwise.
```

Do **not** include dynamic memory entries here.

**Tests:**

- Telegram prompt includes scope note.
- Non-Telegram prompt unchanged.
- Thread prompt mentions thread/topic.
- PII redaction behavior still works.

**Verification command:**

```bash
pytest tests/gateway/test_session_context_prompt.py -q
```

---

### Task 8: Keep persona/topic behavior config-based

**Objective:** Avoid a new persona router for now. Use existing Telegram topic config and channel prompts.

**Files:**

- No required code if existing `group_topics`, `auto_skill`, and `channel_prompt` are sufficient.
- Optional docs update if there is a gateway/Telegram config doc.

**Guidance:**

Use existing config mechanisms:

```yaml
platforms:
  telegram:
    extra:
      group_topics:
        - chat_id: "<telegram_group_id>"
          topics:
            - thread_id: "859"
              name: "Research"
              skill: "deep-research-pro"
      channel_prompts:
        "859": "Use concise Chinese research memos for this topic."
```

Exact config shape must be verified against `resolve_channel_prompt()` and current config parser before documenting.

Product guidance:

- Treat each configured group topic as a lightweight persona/context lane.
- Do not add a persona router in v1.
- Use `auto_skill`/topic skill binding for behavior and use scoped memory for that topic's durable state.
- Keep `dm_topics` out of the scoped memory path.

**Verification:**

- Confirm existing tests around topic skill binding still pass.

```bash
pytest tests/gateway/test_telegram_topic_mode.py tests/gateway/test_telegram_thread_fallback.py -q
```

---

## 6. End-to-End Acceptance Criteria

The implementation is acceptable when all of these are true:

1. In a Telegram forum topic, `scoped_memory(action="add", scope="auto", content="...")` writes a thread-scoped shared memory.
2. The next message in the same topic recalls that memory in the current turn.
3. A different topic in the same group does not receive that thread memory.
4. A normal group message without topic uses chat scope for shared facts.
5. A DM uses user scope.
6. Background memory review can automatically save durable Telegram topic facts to the current topic scope.
7. Background memory review can still save global/profile preferences with the existing `memory` tool.
8. Existing `memory` tool still writes to global/profile `USER.md`/`MEMORY.md` as before.
9. Existing external memory provider tests still pass.
10. No Slack behavior changes.
11. Markdown scoped memory files are under active `HERMES_HOME`, not hardcoded `~/.hermes`.
12. Shared-scope writes produce clear shared-memory warnings.

---

## 7. Full Suggested Test Matrix

Run targeted tests first:

```bash
pytest tests/agent/test_source_scope.py -q
pytest tests/agent/test_scoped_memory_store.py -q
pytest tests/tools/test_telegram_scoped_memory_tool.py -q
pytest tests/gateway/test_session_context_scope_vars.py -q
pytest tests/run_agent/test_telegram_scoped_memory_review.py -q
pytest tests/run_agent/test_telegram_scoped_memory_recall.py -q
```

Then run regression tests touching adjacent behavior:

```bash
pytest tests/gateway/test_telegram_topic_mode.py tests/gateway/test_telegram_thread_fallback.py -q
pytest tests/run_agent/test_memory_provider_init.py tests/agent/test_memory_provider.py -q
pytest tests/tools/test_memory_tool.py -q
```

If the tool registry or agent tool loading changes broadly, also run the relevant broader tool-loading test group after locating current names.

---

## 8. Risks and Mitigations

### Risk: shared memory leaks personal preferences

Mitigation:

- Tool schema tells model to use user scope for private/personal preferences.
- Shared scope responses include warning.
- Default auto scope is still useful, but the model must prefer explicit user scope for personal facts.

### Risk: prompt cache churn

Mitigation:

- Dynamic memories are injected into current user turn, not stable session context prompt.
- `build_session_context_prompt()` only gets static scope instructions.

### Risk: conflict with external memory provider

Mitigation:

- Do not implement scoped memory as a normal external `MemoryProvider` in MVP.
- Keep it as a small internal store/tool plus internal recall hook.

### Risk: Telegram General topic ambiguity

Mitigation:

- Normalize General topic to thread id `"1"` consistently in source scope tests.
- Do not let General topic silently fall back to chat scope.

### Risk: registry/tool-loading side effects

Mitigation:

- Add a narrow built-in tool with tests.
- Avoid touching existing `memory` tool behavior.

### Risk: scoped memory root contamination

Mitigation:

- Always derive the scoped memory root from active `get_hermes_home()`.
- Add tests proving different root paths do not collide.

### Risk: Markdown files are less queryable than SQLite

Mitigation:

- Accept this for MVP because scoped topic memory should stay small and human-readable.
- Keep per-scope entry limits low.
- Use recent-entry fallback for topic recall instead of relying on sophisticated search.
- Leave migration to SQLite/FTS as a later optimization only if Markdown proves insufficient.

### Risk: no per-entry IDs makes deletes less precise

Mitigation:

- Accept this for MVP because scoped memories are intended to be small, readable Markdown files that can be manually curated.
- Prefer append/read/search in the agent tool path.
- If remove is needed, require exact text or an unambiguous unique substring.

---

## 9. Suggested Implementation Order

1. `agent/source_scope.py` + tests.
2. `gateway/session_context.py` contextvar additions + tests.
3. `agent/scoped_memory_store.py` + tests.
4. `tools/telegram_scoped_memory_tool.py` + tool registry + tests.
5. Automatic scoped memory extraction via existing background review + tests.
6. Telegram-only per-turn recall hook + tests.
7. Static Telegram scope note in `gateway/session.py` + tests.
8. Optional docs/config example for Telegram topic usage.
9. Run full targeted regression matrix.

This ordering keeps every step independently testable and rollback-friendly.

---

## 10. Resolved Decisions Before Implementation

1. Tool name decision: use `scoped_memory`.
   - Rationale: v1 is Telegram-only, but the concept is not Telegram-specific and can later support other scoped surfaces without renaming the tool.

2. Recall injection point decision: use the existing memory prefetch/user-message injection path in `run_agent.py`.
   - Current code has external memory prefetch before the tool loop and injects fenced context into the current user message at API-call time. Implement there rather than mutating the stable system prompt.

3. Profile/storage decision: rely on active `HERMES_HOME` for storage isolation.
   - Rationale: this matches existing global memory behavior and keeps the implementation small.
   - Do not add profile-specific storage plumbing in v1; the scoped memory file root under `HERMES_HOME` is the real isolation boundary.

4. Storage/search decision: use Markdown files and simple bounded text search in v1.
   - Rationale: this matches existing `MEMORY.md`, keeps topic memory inspectable, and avoids SQLite until the product need is proven.

5. Entry format decision: use plain Markdown entries without hidden stable IDs.
   - Rationale: scoped memories should stay easy to read and manually curate. If removal is needed, use exact text or an unambiguous unique substring.

6. Recall decision: use a conservative hybrid with minimal code change.
   - Search current topic memory first.
   - If matches are weak or absent, include at most 1-3 recent current-topic entries as soft background.
   - Keep the total recall block small, e.g. max 5 entries.
   - Present memory as preference/context, not a strict rule; current user instructions override recalled memory.

7. Explicit `read/search` decision: `scope="auto"` returns both current scoped memory and user-level memory.
   - Rationale: user-level preferences such as concise formatting or coding workflow preferences are useful across topics.
   - Current topic/chat scoped memory is listed first and takes precedence over user-level memory when they conflict.
   - Entries must be clearly labeled, e.g. `[thread/shared/background]` and `[user/private/background]`.
   - Explicit `scope="thread"`, `scope="chat"`, or `scope="user"` restricts the operation to that scope only.

8. Automatic extraction decision: include it in v1 through the existing background memory-review path.
   - Rationale: Hermes already automatically creates useful user-level memory; scoped topic memory should get the same benefit.
   - Keep it conservative: save only durable topic decisions, task/project state, and clear cross-topic Telegram preferences.
   - Do not add a new always-on extractor; reuse existing review cadence and tool-calling behavior.
