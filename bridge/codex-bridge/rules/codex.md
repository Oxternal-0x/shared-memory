---
trigger: always_on
---

# Shared Project Memory Protocol

Root: `<SHARED_MEMORY_ROOT>`
Active domains: `<project-slug-1>`, `<project-slug-2>` (for example, `example-service`)

Rules for every project session:

1. **Consult memory before starting work**: At the beginning of each session, run `python3 tools/memory.py status --project <slug>`, `python3 tools/memory.py search "<topic>"`, or `python3 tools/memory.py export-context --project <slug>` from `<SHARED_MEMORY_ROOT>` before designing or modifying code.
2. **Check for concurrent edits before writing**: Run `git status --short` and `git log -n 3 --oneline` in `<SHARED_MEMORY_ROOT>`; never overwrite uncommitted changes from another agent session—inspect and merge cleanly first.
3. **Record verified decisions and completed milestones**: Log architectural choices as numbered ADRs in `projects/<slug>/decisions/NNNN-<slug>.md`, append completed milestones with ISO dates (`YYYY-MM-DD`) to `projects/<slug>/history.md`, and mark completed items `[x]` in `projects/<slug>/overview.md`.
4. **Maintain unresolved issues and next actions**: Keep `## Current Objectives`, `## Unresolved Issues`, and `## Next Actions` in `projects/<slug>/overview.md` current after every milestone.
5. **Rebuild and validate the SQLite index after every memory change**: Run `python3 tools/memory.py index && python3 tools/memory.py check`, then commit Markdown updates in Git (never commit `.memory/index.sqlite`).
6. **Never store credentials or sensitive personal data**: Do not write API keys, tokens, passwords, private keys, `.env` dumps, or private PII into memory files—reference secrets by environment variable or Keychain/vault item name only.
