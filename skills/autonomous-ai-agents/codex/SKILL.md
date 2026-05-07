---
name: codex
description: "Delegate coding to OpenAI Codex CLI or local Codex desktop app for repo edits, reviews, branches, worktrees, and PRs."
version: 1.1.0
author: Hermes Agent
license: MIT
metadata:
  hermes:
    tags: [Coding-Agent, Codex, OpenAI, Code-Review, Refactoring, Desktop-App]
    related_skills: [claude-code, hermes-agent, using-git-worktrees, github-pr-workflow, github-code-review]
---

# Codex CLI and Desktop App

Delegate coding tasks to [Codex](https://github.com/openai/codex) from Hermes. Codex may be available as either the terminal CLI or as a local desktop app. Treat both as local tools for coding workflows, but do not assume the desktop app exposes a generic API or CLI.

## When to Use

- Building features
- Refactoring
- Repo edits that benefit from an autonomous coding agent
- Branch and worktree management
- PR reviews and GitHub PR work
- Batch issue fixing

Use the **Codex CLI** for simple one-shot or background coding tasks. Use the **Codex desktop app** when the user asks for it, or when a visual repo handoff, diff review, branch/worktree inspection, or parallel Codex thread would help.

If the user explicitly asks for terminal-only execution, use the CLI.

## Computer Use Boundary

This skill is for coding work. Do not infer browser, desktop-control, account-creation, or reservation workflows from a Codex request.

Using Codex desktop for a coding handoff may involve opening the repo and entering the coding prompt in Codex. For non-Codex browser or desktop-control work, use Computer Use or browser automation only when the user explicitly asks for it, such as "use Computer Use", "open/click/type in the app", "control the browser", or an equivalent direct instruction. If a request combines repo work with an explicit Computer Use task, use Codex for the repo portion and the appropriate UI automation tool for the desktop/browser portion.

## Prerequisites

- A git repository. Codex coding workflows should run inside a repo. Use `mktemp -d && git init` for scratch work.
- Codex CLI installed for CLI workflows: `npm install -g @openai/codex`
- OpenAI auth configured: either `OPENAI_API_KEY` or Codex OAuth credentials
  from the Codex CLI login flow
- Codex desktop app installed and signed in for desktop workflows.
- Clean or intentionally isolated Git state. For non-trivial edits, use a rollback-friendly branch or worktree.
- Use `pty=true` for CLI calls. Codex is interactive and can hang without a PTY.

For Hermes itself, `model.provider: openai-codex` uses Hermes-managed Codex
OAuth from `~/.hermes/auth.json` after `hermes auth add openai-codex`. For the
standalone Codex CLI, a valid CLI OAuth session may live under
`~/.codex/auth.json`; do not treat a missing `OPENAI_API_KEY` alone as proof
that Codex auth is missing.

## Desktop App

Do not assume there is a Codex desktop API, URL scheme, or CLI bridge. Treat the app as a local UI handoff target.

```bash
open -a "Codex" /path/to/repo-or-worktree
```

For a Codex desktop coding handoff, opening the repo and entering the task prompt is allowed. After any desktop handoff, verify results yourself with Git diff, file reads, tests, PR state, or user-provided Codex output before claiming completion.

## One-Shot CLI Tasks

```python
terminal(command="codex exec 'Add dark mode toggle to settings'", workdir="~/project", pty=true)
```

For scratch work, Codex needs a git repo:

```python
terminal(command="cd $(mktemp -d) && git init && codex exec 'Build a snake game in Python'", pty=true)
```

## Background CLI Mode for Long Tasks

```python
# Start in background with PTY
terminal(command="codex exec --full-auto 'Refactor the auth module'", workdir="~/project", background=true, pty=true)
# Returns session_id

# Monitor progress
process(action="poll", session_id="<id>")
process(action="log", session_id="<id>")

# Send input if Codex asks a question
process(action="submit", session_id="<id>", data="yes")

# Kill if needed
process(action="kill", session_id="<id>")
```

## Key CLI Flags

| Flag | Effect |
|------|--------|
| `exec "prompt"` | One-shot execution, exits when done |
| `--full-auto` | Sandboxed but auto-approves file changes in workspace |
| `--yolo` | No sandbox, no approvals. Fastest and most dangerous |

## PR Reviews

Clone to a temp directory for safe review:

```python
terminal(command="REVIEW=$(mktemp -d) && git clone https://github.com/user/repo.git $REVIEW && cd $REVIEW && gh pr checkout 42 && codex review --base origin/main", pty=true)
```

Desktop alternative:

```bash
REVIEW=$(mktemp -d)
git clone https://github.com/user/repo.git "$REVIEW"
git -C "$REVIEW" fetch origin pull/42/head:pr-42
git -C "$REVIEW" checkout pr-42
open -a "Codex" "$REVIEW"
```

Then verify any Codex desktop output yourself before posting comments or approving changes.

## Parallel Issue Fixing with Worktrees

```python
# Create worktrees
terminal(command="git worktree add -b fix/issue-78 /tmp/issue-78 main", workdir="~/project")
terminal(command="git worktree add -b fix/issue-99 /tmp/issue-99 main", workdir="~/project")

# Launch Codex CLI in each
terminal(command="codex --yolo exec 'Fix issue #78: <description>. Commit when done.'", workdir="/tmp/issue-78", background=true, pty=true)
terminal(command="codex --yolo exec 'Fix issue #99: <description>. Commit when done.'", workdir="/tmp/issue-99", background=true, pty=true)

# Monitor
process(action="list")

# After completion, push and create PRs
terminal(command="cd /tmp/issue-78 && git push -u origin fix/issue-78")
terminal(command="gh pr create --repo user/repo --head fix/issue-78 --title 'fix: ...' --body '...'")

# Cleanup only after approval if worktree removal is destructive
terminal(command="git worktree remove /tmp/issue-78", workdir="~/project")
```

Desktop alternative for parallel threads:

```bash
git worktree add -b fix/issue-78 /tmp/issue-78 main
git worktree add -b fix/issue-99 /tmp/issue-99 main
open -a "Codex" /tmp/issue-78
open -a "Codex" /tmp/issue-99
```

Use desktop parallelism only when the user can benefit from visual thread separation. Keep each Codex thread tied to a separate worktree.

## Batch PR Reviews

```python
# Fetch all PR refs
terminal(command="git fetch origin '+refs/pull/*/head:refs/remotes/origin/pr/*'", workdir="~/project")

# Review multiple PRs in parallel
terminal(command="codex exec 'Review PR #86. git diff origin/main...origin/pr/86'", workdir="~/project", background=true, pty=true)
terminal(command="codex exec 'Review PR #87. git diff origin/main...origin/pr/87'", workdir="~/project", background=true, pty=true)

# Post results
terminal(command="gh pr comment 86 --body '<review>'", workdir="~/project")
```

For desktop review, open separate review worktrees or branches in Codex desktop, then independently inspect diffs before posting GitHub comments.

## Rules

1. **Codex is for coding.** Keep this skill scoped to repo edits, reviews, branches, worktrees, and PRs.
2. **Computer Use is explicit for non-Codex UI work.** Do not turn a Codex coding request into browser or unrelated desktop control unless the user directly asks for that Computer Use task.
3. **Desktop app is local, not an API.** Launch it through OS facilities. Do not assume generic API, URL scheme, or CLI bridge access.
4. **Fallback safely.** If desktop is unavailable or blocked by permissions, use Codex CLI when available, otherwise use Hermes native tools or another approved coding agent.
5. **Always use `pty=true` for CLI.** Codex CLI is interactive and can hang without a PTY.
6. **Git repo required.** Codex should run inside a git directory. Use `mktemp -d && git init` for scratch.
7. **Use `exec` for CLI one-shots.** `codex exec "prompt"` runs and exits cleanly.
8. **Background for long CLI tasks.** Use `background=true` and monitor with `process`.
9. **Verify before claiming success.** Check Git diff, files, tests, PR state, or user-provided Codex output before saying the work is complete.
