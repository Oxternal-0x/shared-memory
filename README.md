# Shared Memory & Cross-Agent Governance Engine

**Local-First Cross-Agent Memory & Governance Infrastructure** — a zero-dependency Python 3 memory engine and reversible plugin/MCP bridge that gives multiple AI coding agents (**Codex CLI / Ollama proxy** and **Antigravity**) a shared, Git-audited source of truth with concurrent SQLite FTS5 search, automated ADR validation, and secret-hygiene enforcement.

---

## Why This Exists

Running multiple coding agents against the same codebase quickly creates context drift:

- Vendor-hosted memory silos lock architectural context inside one tool and cannot be diffed or reviewed in Git.
- Committing binary SQLite files to Git causes unresolvable merge conflicts across concurrent sessions.
- Ad-hoc Markdown notes rot without deterministic schema validation, index freshness checks, or secret scanning.

This repository separates **authoritative state** (plain Markdown + YAML frontmatter tracked in Git) from **derived query speed** (a gitignored, WAL-mode SQLite FTS5 index rebuilt atomically by a zero-dependency Python 3 CLI), and connects multiple agents through a **reversible `codex-bridge` plugin + Docker MCP Gateway** pattern.

---

## Architecture

```mermaid
flowchart TD
    subgraph Agents["Cross-Agent Execution Layer"]
        Codex["Codex CLI / Ollama Proxy<br/>(~/.codex/AGENTS.md)"]
        AGY["Antigravity<br/>(~/.gemini/config/plugins/codex-bridge/)"]
    end

    subgraph Bridge["Reversible Bridge & Tool Plane"]
        Plugin["codex-bridge Plugin<br/>(plugin.json + rules/codex.md)"]
        Gateway["Docker MCP Gateway<br/>(docker mcp gateway run --profile ...)"]
    end

    subgraph Engine["Local-First Memory & Governance Engine"]
        CLI["tools/memory.py<br/>(Zero-Dep Python 3 Stdlib CLI)"]
        SOT["Markdown + YAML Frontmatter<br/>(Git-Tracked Source of Truth)<br/>overview.md | history.md | decisions/*.md"]
        DB[("Derived SQLite FTS5 Index<br/>.memory/index.sqlite<br/>(Gitignored, WAL Mode, mode=ro reads)")]
    end

    Codex --> CLI
    Codex --> Gateway
    AGY --> Plugin
    Plugin --> CLI
    Plugin --> Gateway
    CLI -- "Parse + SHA-256 + Secret Scan" --> SOT
    CLI -- "Atomic Rebuild (.tmp -> replace)" --> DB
    DB -- "BM25 Search / Status / ADRs / Context Brief" --> CLI
```

---

## Key Engineering & Governance Guarantees

| Capability | Implementation in `tools/memory.py` | Operational Benefit |
| :--- | :--- | :--- |
| **Zero Runtime Dependencies** | Python 3 stdlib only (`sqlite3`, `pathlib`, `re`, `json`, `hashlib`, `argparse`, `subprocess`). | Runs in any locked-down CI, air-gapped dev machine, or local agent sandbox with zero `pip install`. |
| **Atomic WAL-Mode FTS5 Index** | Builds `.memory/index.sqlite.tmp` with `PRAGMA journal_mode=WAL`, checkpoints, and atomically replaces `.memory/index.sqlite`. Queries open `file:...?mode=ro`. | Concurrent reads across Codex CLI and Antigravity never block or corrupt the index, and binary diffs never enter Git. |
| **Deterministic Structure Checks** | `check` enforces `overview.md` frontmatter (`project`) and required sections (`Current Objectives`, `Unresolved Issues`, `Next Actions`), `history.md`, and `decisions/*.md`. | Guarantees predictable structured extraction for `status`, `adrs`, and `export-context`. |
| **ADR Metadata Validation** | Validates every `decisions/*.md` file declares an `id` and a valid `status` (`proposed`, `accepted`, or `superseded`). | Prevents malformed or unindexed architectural decisions from silently accumulating. |
| **Automated Secret Hygiene** | Scans all repository `*.md` files against high-confidence patterns (API keys, GitHub PATs, AWS Access Keys, PEM private key blocks, literal Bearer tokens) and exits non-zero on hit. | Blocks accidental credential leaks before commits reach remote repositories. |
| **SHA-256 Index Freshness** | Compares SHA-256 hashes of every Markdown file on disk against the `documents` table in SQLite. | Fails `check` immediately if Markdown was edited without rebuilding the index. |
| **Reversible Agent Parity** | Drop-in `bridge/codex-bridge/` plugin for Antigravity + `bridge/codex-agents-snippet.md` for Codex CLI, backed by Docker MCP Gateway. | Install with one copy, uninstall cleanly by deleting one plugin folder—no destructive mutation of global configs. |

---

## Repository Layout

```text
.
├── README.md                                          # Architecture, quickstart, bridge & parity guide
├── MEMORY_PROTOCOL.md                                 # Cross-agent read/write/commit governance protocol
├── tools/
│   └── memory.py                                      # Zero-dependency Python 3 FTS5 indexer, query & check CLI
├── templates/
│   ├── project-overview-template.md                   # Starter overview.md with required sections
│   └── adr-template.md                                # Starter Architecture Decision Record template
├── examples/
│   └── projects/
│       └── example-service/                           # Synthetic reference domain (zero PII)
│           ├── overview.md
│           ├── history.md
│           └── decisions/
│               └── 0001-local-first-storage.md
└── bridge/
    ├── codex-bridge/                                  # Reversible Antigravity plugin template
    │   ├── plugin.json
    │   ├── mcp_config.json                            # Docker MCP Gateway template (<MCP_GATEWAY_PROFILE>)
    │   └── rules/
    │       └── codex.md                               # Protocol rules (<SHARED_MEMORY_ROOT> placeholder)
    └── codex-agents-snippet.md                        # Matching ~/.codex/AGENTS.md snippet for Codex CLI
```

---

## Quickstart

Requires **Python 3.10+** (standard library only; SQLite FTS5 enabled).

### 1. Build the index and run full governance validation (works out of the box)

When no `projects/` directory is populated yet, `tools/memory.py` automatically targets `examples/projects/` so you can verify the full pipeline immediately:

```bash
python3 tools/memory.py index
python3 tools/memory.py check
```

### 2. Query across domains

```bash
# BM25 full-text search (supports --project, --kind, --limit, --json)
python3 tools/memory.py search "sqlite"
python3 tools/memory.py search "local-first" --project example-service --json

# Structured objectives, unresolved issues, and next actions
python3 tools/memory.py status
python3 tools/memory.py status --project example-service

# List Architecture Decision Records (filterable by --project and --status)
python3 tools/memory.py adrs
python3 tools/memory.py adrs --status accepted

# Export a compact Markdown context brief for an agent session
python3 tools/memory.py export-context --project example-service
```

### 3. Adopt for your own projects

Create a `projects/<your-domain>/` directory (for example by copying `examples/projects/example-service/` or using `templates/`). Once `projects/` contains at least one domain directory, `tools/memory.py` automatically switches from `examples/projects/` to `projects/`.

You can also override paths explicitly via CLI flags or environment variables:

```bash
# CLI flags
python3 tools/memory.py --root /path/to/memory-repo --projects-dir projects index
python3 tools/memory.py check --require-domain my-service

# Environment variables
export SHARED_MEMORY_ROOT="/path/to/memory-repo"
export SHARED_MEMORY_PROJECTS_DIR="projects"
export SHARED_MEMORY_REQUIRED_DOMAINS="my-service,platform-core"
```

---

## Reversible `codex-bridge` Plugin & MCP Gateway Pattern

To give both **Antigravity** and **Codex CLI** (including local **Ollama proxy** setups) identical memory rules and shared MCP tools without modifying core tool binaries:

### 1. Install the Antigravity plugin (reversible)

```bash
# Copy the template plugin into Antigravity's plugin directory
mkdir -p ~/.gemini/config/plugins
cp -R bridge/codex-bridge ~/.gemini/config/plugins/codex-bridge
```

Then replace the two placeholders inside `~/.gemini/config/plugins/codex-bridge/`:

- In `rules/codex.md`: replace `<SHARED_MEMORY_ROOT>` with the absolute path to your local memory repository and list your active domain slugs.
- In `mcp_config.json`: replace `<MCP_GATEWAY_PROFILE>` with your Docker MCP Gateway profile name (`docker mcp gateway run --profile <profile>`).

**Reversible uninstall:**

```bash
rm -rf ~/.gemini/config/plugins/codex-bridge
```

### 2. Wire Codex CLI / Ollama Proxy

Append the snippet from [bridge/codex-agents-snippet.md](bridge/codex-agents-snippet.md) to `~/.codex/AGENTS.md` and replace `<SHARED_MEMORY_ROOT>` with your memory repository path.

---

## Cross-Agent Parity Smoke Check

Run this checklist after wiring both agents to verify end-to-end parity and hygiene:

1. **Deterministic Index & Governance Check**:
   ```bash
   python3 tools/memory.py index && python3 tools/memory.py check
   ```
   Confirm exit code `0` and output reporting all domains valid, ADR metadata valid, secret scan clean, and SQLite index fresh.

2. **Identical Read Parity Across Agents**:
   - In **Codex CLI** (or Ollama-proxied Codex session), run:
     `python3 tools/memory.py export-context --project example-service`
   - In **Antigravity**, run the exact same command from `<SHARED_MEMORY_ROOT>`.
   - Verify both agents return byte-identical context briefs and identical JSON from `python3 tools/memory.py adrs --json`.

3. **Staleness Detection Check**:
   - Temporarily modify a Markdown line in `overview.md` without re-indexing and run `python3 tools/memory.py check`.
   - Confirm it exits non-zero with `SQLite index is stale compared to Markdown files; run 'index'`.
   - Revert the edit (or re-run `index`) and confirm `check` returns `0`.

4. **Git Hygiene Check**:
   - Confirm `.memory/` and `*.sqlite*` are excluded by `.gitignore` and never appear in `git status --short`.
   - Remove `.memory/` anytime to verify the repository stays 100% plain-text and rebuilds cleanly on the next `python3 tools/memory.py index`.

---

## Security Boundaries

- **Never commit `.memory/index.sqlite`** or SQLite WAL/SHM sidecar files.
- **Never store secrets or PII** in Markdown memory records; reference secrets strictly by environment variable or Keychain/vault item name.
- Run `python3 tools/memory.py check` in pre-commit hooks or CI to enforce schema, ADR validity, index freshness, and secret-pattern hygiene automatically.
