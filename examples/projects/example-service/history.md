---
project: example-service
title: Example Service Development History
kind: history
updated: 2026-01-15
status: active
tags: [history, milestones]
---

# Example Service Development History

## Development History

### 2026-01-15 — Cross-Agent Parity Baseline Verified
- Verified identical query results from `tools/memory.py search`, `status`, `adrs`, and `export-context` across independent agent sessions.
- Confirmed `.memory/index.sqlite` remains gitignored and deterministically rebuildable from Markdown files.

### 2026-01-10 — Initial Memory Structure Created
- Created `overview.md`, `history.md`, and `decisions/0001-local-first-storage.md`.
- Adopted ADR-0001 establishing Markdown + Git as the sole source of truth with derived SQLite FTS5 WAL indexing.
