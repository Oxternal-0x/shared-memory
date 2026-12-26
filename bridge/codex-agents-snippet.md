# Codex CLI `AGENTS.md` Snippet

Add this block to `~/.codex/AGENTS.md` (replacing `<SHARED_MEMORY_ROOT>` with your local checkout path) so Codex CLI / Ollama proxy sessions follow the exact same memory protocol as Antigravity's `codex-bridge` plugin.

```markdown
## Shared Project Memory Protocol

- Root: `<SHARED_MEMORY_ROOT>`
- Query before starting project work:
  - `python3 tools/memory.py status --project <slug>`
  - `python3 tools/memory.py search "<topic>"`
  - `python3 tools/memory.py export-context --project <slug>`
- Before editing memory files, check `git status --short` and `git log -n 3 --oneline` in `<SHARED_MEMORY_ROOT>` to avoid clobbering concurrent agent edits.
- After architecture or milestone changes, update Markdown under `projects/<slug>/` (`overview.md`, `history.md`, `decisions/NNNN-<slug>.md`), run `python3 tools/memory.py index && python3 tools/memory.py check`, and commit in Git (never commit `.memory/index.sqlite`).
- Never store credentials, tokens, private keys, or PII in memory files.
```
