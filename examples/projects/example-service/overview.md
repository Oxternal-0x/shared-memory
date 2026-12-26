---
project: example-service
title: Example Service
kind: overview
updated: 2026-01-15
status: active
tags: [architecture, local-first, sqlite, governance]
---

# Example Service

## Summary

Synthetic reference service demonstrating the local-first Markdown + Git + SQLite FTS5 memory format. It tracks a lightweight event-ingestion API whose architecture decisions, milestones, and operational risks are shared across multiple coding agents without cloud memory lock-in.

## Current Objectives

- [x] Establish local-first Markdown and SQLite FTS5 memory schema
- [ ] Add automated CI check running `python3 tools/memory.py index && python3 tools/memory.py check`
- [ ] Enforce ADR creation for all storage and protocol boundary changes

## Unresolved Issues

- [ ] Decide retention window for dead-letter queue payloads before production rollout
- [ ] Benchmark FTS5 query latency at 5,000+ Markdown records

## Next Actions

- [ ] Wire `codex-bridge` plugin into Antigravity and `AGENTS.md` into Codex CLI
- [ ] Run cross-agent parity smoke check across two independent agent sessions
- [ ] Add second ADR documenting schema migration strategy
