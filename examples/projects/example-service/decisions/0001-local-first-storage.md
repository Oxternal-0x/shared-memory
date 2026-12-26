---
id: ADR-0001
title: Use Local-First Markdown and SQLite FTS5 for Cross-Agent Memory
project: example-service
date: 2026-01-10
status: accepted
tags: [architecture, local-first, sqlite, fts5]
---

# ADR-0001: Use Local-First Markdown and SQLite FTS5 for Cross-Agent Memory

## Context

Multiple AI coding agents (such as Codex CLI with a local Ollama proxy and Antigravity) need shared access to project state, active objectives, unresolved issues, and architectural decisions. Vendor-specific cloud memory stores create lock-in, opaque state, and drift between tools, while committing binary SQLite databases directly to Git causes unresolvable merge conflicts.

## Decision

1. Store all authoritative project memory as plain Markdown files with flat YAML frontmatter under `projects/<domain>/` tracked in Git.
2. Derive a local SQLite FTS5 index (`.memory/index.sqlite`, gitignored) using `PRAGMA journal_mode=WAL` and atomic temporary-file replacement (`index.sqlite.tmp` -> `index.sqlite`) via a zero-dependency Python 3 CLI (`tools/memory.py`).
3. Enforce structural integrity, ADR status validity, index freshness (SHA-256 comparison), and secret-hygiene regex checks before every commit via `python3 tools/memory.py check`.

## Alternatives Considered

- **Cloud vector database / hosted memory SaaS** — rejected due to vendor lock-in, network dependency, and lack of Git-native code review over architectural state changes.
- **Git-tracked binary SQLite database** — rejected because concurrent edits across agents or branches produce binary merge conflicts.
- **Unstructured plain notes without an index** — rejected because agents cannot run fast BM25 full-text queries or deterministic JSON/context exports as repositories grow.

## Consequences

- Any agent or human can inspect, diff, review, and revert memory changes with standard Git workflows.
- Multiple agents can run concurrent read-only queries (`mode=ro`) against the WAL-mode SQLite index without lock contention.
- Contributors must run `python3 tools/memory.py index && python3 tools/memory.py check` after editing Markdown memory files; CI or pre-commit hooks catch stale indexes immediately.
