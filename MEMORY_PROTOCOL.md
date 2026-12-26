# Shared Memory Protocol

This protocol governs how multiple coding agents (for example, Codex CLI / Ollama proxy and Antigravity) read, update, and validate shared project memory without drift or merge conflicts.

## 1. Source-of-Truth Rules

- **Write only to Markdown files** under `projects/<domain>/` (or `examples/projects/<domain>/` during evaluation).
- **Never commit `.memory/index.sqlite`**. Always regenerate it deterministically with `python3 tools/memory.py index`.
- **Keep files focused and structured** using the required headings so the indexer can extract objectives, issues, next actions, and ADRs deterministically.

## 2. Standard Domain Layout

Each domain under `projects/<domain>/` contains:

- `overview.md` — YAML frontmatter (`project`, `title`, `kind: overview`, `updated`, `status`, `tags`) plus `## Summary`, `## Current Objectives`, `## Unresolved Issues`, and `## Next Actions`.
- `history.md` — `## Development History` with reverse-chronological ISO-dated (`YYYY-MM-DD`) entries.
- `decisions/NNNN-<slug>.md` — immutable-style Architecture Decision Records (ADRs) with frontmatter `id` and `status: proposed | accepted | superseded`.

## 3. Update Workflow

1. Read current state before designing or editing code:
   ```bash
   python3 tools/memory.py status --project <domain>
   python3 tools/memory.py export-context --project <domain>
   ```
2. Check for concurrent edits in the memory root before writing:
   ```bash
   git status --short && git log -n 3 --oneline
   ```
3. Edit Markdown files cleanly (mark completed items `[x]`, append new history entries with ISO date `YYYY-MM-DD`, create a new numbered ADR rather than rewriting accepted history).
4. Rebuild and validate:
   ```bash
   python3 tools/memory.py index && python3 tools/memory.py check
   ```
5. Commit Markdown updates with a clear conventional message:
   ```bash
   git add projects/ && git commit -m "memory(<domain>): <short summary>"
   ```

## 4. Security Boundaries

- Never store credentials, bearer tokens, private keys, `.env` dumps, or personal/client PII in this repository.
- Reference secrets by environment variable name or Keychain/vault item name only.
- `python3 tools/memory.py check` fails non-zero if a high-confidence secret pattern is detected in any Markdown file.
