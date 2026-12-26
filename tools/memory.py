#!/usr/bin/env python3
"""Local-first Markdown + Git + SQLite FTS5 project memory indexer and query CLI.

Zero external dependencies (Python 3 stdlib only). Safe for concurrent reads by
multiple agents (e.g., Codex CLI and Antigravity) using SQLite WAL mode and
atomic index replacement.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import pathlib
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from typing import Any

DEFAULT_ROOT = pathlib.Path(
    os.environ.get("SHARED_MEMORY_ROOT", str(pathlib.Path(__file__).resolve().parent.parent))
).resolve()
SCHEMA_VERSION = "1"

REQUIRED_OVERVIEW_SECTIONS = (
    "Current Objectives",
    "Unresolved Issues",
    "Next Actions",
)

VALID_ADR_STATUSES = ("proposed", "accepted", "superseded")

PREFERENCES_PROJECT = os.environ.get("SHARED_MEMORY_PREFERENCES_PROJECT", "").strip()
PREFERENCE_DOCS = (
    ("vision.md", "Vision"),
    ("architecture.md", "Architecture"),
    ("roadmap.md", "Roadmap"),
)

SECRET_PATTERNS = (
    ("OpenAI/API key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("GitHub PAT", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{20,}\b")),
    ("AWS Access Key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Bearer token literal", re.compile(r"Bearer\s+[A-Za-z0-9._-]{24,}")),
)


def resolve_paths(args: argparse.Namespace) -> tuple[pathlib.Path, pathlib.Path, pathlib.Path, pathlib.Path]:
    """Resolve (root, projects_dir, memory_dir, db_path) from CLI flags or environment."""
    root = pathlib.Path(args.root).resolve() if getattr(args, "root", None) else DEFAULT_ROOT
    memory_dir = root / ".memory"
    db_path = memory_dir / "index.sqlite"

    explicit_projects = getattr(args, "projects_dir", None) or os.environ.get("SHARED_MEMORY_PROJECTS_DIR")
    if explicit_projects:
        p = pathlib.Path(explicit_projects)
        projects_dir = p.resolve() if p.is_absolute() else (root / p).resolve()
    else:
        primary = root / "projects"
        fallback = root / "examples" / "projects"
        if primary.is_dir() and any(d.is_dir() and not d.name.startswith(".") for d in primary.iterdir()):
            projects_dir = primary
        elif fallback.is_dir():
            projects_dir = fallback
        else:
            projects_dir = primary

    return root, projects_dir, memory_dir, db_path


def discover_domains(projects_dir: pathlib.Path) -> list[str]:
    """Return sorted project domain directory slugs under projects_dir."""
    if not projects_dir.is_dir():
        return []
    return sorted(
        d.name for d in projects_dir.iterdir() if d.is_dir() and not d.name.startswith(".")
    )


def parse_frontmatter(text: str) -> tuple[dict[str, Any], str]:
    """Parse simple flat YAML frontmatter without external dependencies."""
    if not text.startswith("---\n"):
        return {}, text
    end = text.find("\n---\n", 4)
    if end == -1:
        return {}, text
    raw = text[4:end]
    body = text[end + 5 :]
    meta: dict[str, Any] = {}
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        key, val = line.split(":", 1)
        key = key.strip()
        val = val.strip()
        if val.startswith("[") and val.endswith("]"):
            inner = val[1:-1].strip()
            meta[key] = [x.strip().strip("'\"") for x in inner.split(",") if x.strip()] if inner else []
        else:
            meta[key] = val.strip("'\"")
    return meta, body


def split_sections(body: str) -> dict[str, str]:
    """Split Markdown body by level-2 (## ) headings."""
    sections: dict[str, str] = {}
    current = "_preamble"
    buf: list[str] = []
    for line in body.splitlines():
        if line.startswith("## "):
            sections[current] = "\n".join(buf).strip()
            current = line[3:].strip()
            buf = []
        else:
            buf.append(line)
    sections[current] = "\n".join(buf).strip()
    return sections


def parse_checklist_items(section_text: str) -> list[tuple[str, str]]:
    """Return list of (state, text) for bullet/checkbox lines."""
    items: list[tuple[str, str]] = []
    for line in section_text.splitlines():
        m = re.match(r"^\s*[-*]\s+\[([ xX])\]\s+(.+)$", line)
        if m:
            state = "done" if m.group(1).lower() == "x" else "open"
            items.append((state, m.group(2).strip()))
            continue
        m2 = re.match(r"^\s*[-*]\s+(.+)$", line)
        if m2:
            items.append(("open", m2.group(1).strip()))
    return items


def git_head_commit(root: pathlib.Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(root), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out.strip()
    except Exception:
        return "uncommitted"


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA synchronous=NORMAL;")
    conn.executescript(
        """
        DROP TABLE IF EXISTS meta;
        DROP TABLE IF EXISTS documents;
        DROP TABLE IF EXISTS docs_fts;
        DROP TABLE IF EXISTS decisions;
        DROP TABLE IF EXISTS items;

        CREATE TABLE meta (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            rel_path TEXT UNIQUE NOT NULL,
            project TEXT NOT NULL,
            kind TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            updated TEXT NOT NULL,
            tags TEXT NOT NULL,
            sha256 TEXT NOT NULL,
            body TEXT NOT NULL
        );

        CREATE VIRTUAL TABLE docs_fts USING fts5(
            rel_path UNINDEXED,
            project,
            kind,
            title,
            tags,
            body,
            tokenize='porter unicode61'
        );

        CREATE TABLE decisions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            adr_id TEXT NOT NULL,
            project TEXT NOT NULL,
            title TEXT NOT NULL,
            status TEXT NOT NULL,
            date TEXT NOT NULL,
            rel_path TEXT UNIQUE NOT NULL
        );

        CREATE TABLE items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            project TEXT NOT NULL,
            category TEXT NOT NULL,
            state TEXT NOT NULL,
            text TEXT NOT NULL,
            rel_path TEXT NOT NULL
        );
        """
    )


def infer_kind(rel_path: pathlib.Path, meta: dict[str, Any]) -> str:
    if "kind" in meta and meta["kind"]:
        return str(meta["kind"])
    if rel_path.name == "overview.md":
        return "overview"
    if rel_path.name == "history.md":
        return "history"
    if "decisions" in rel_path.parts:
        return "adr"
    return "note"


def infer_title(body: str, meta: dict[str, Any], fallback: str) -> str:
    if meta.get("title"):
        return str(meta["title"])
    for line in body.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return fallback


def rel_display(path: pathlib.Path, root: pathlib.Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def cmd_index(args: argparse.Namespace) -> int:
    root, projects_dir, memory_dir, db_path = resolve_paths(args)
    if not projects_dir.is_dir():
        raise SystemExit(f"Projects directory not found: {projects_dir}")

    memory_dir.mkdir(parents=True, exist_ok=True)
    tmp_db = memory_dir / "index.sqlite.tmp"
    for suffix in ("", "-wal", "-shm"):
        p = memory_dir / f"index.sqlite.tmp{suffix}"
        if p.exists():
            p.unlink()

    conn = sqlite3.connect(tmp_db)
    init_db(conn)

    md_files = sorted(projects_dir.rglob("*.md"))
    doc_count = 0
    adr_count = 0
    item_count = 0

    for md in md_files:
        rel_str = rel_display(md, root)
        rel_path = pathlib.Path(rel_str)
        parts = md.relative_to(projects_dir).parts
        project = parts[0] if parts else "unknown"
        raw = md.read_text(encoding="utf-8")
        sha = hashlib.sha256(raw.encode("utf-8")).hexdigest()
        meta, body = parse_frontmatter(raw)
        kind = infer_kind(rel_path, meta)
        title = infer_title(body, meta, md.stem)
        status = str(meta.get("status", "active"))
        updated = str(meta.get("updated", meta.get("date", "")))
        tags_val = meta.get("tags", [])
        tags = ", ".join(tags_val) if isinstance(tags_val, list) else str(tags_val)

        conn.execute(
            """
            INSERT INTO documents (rel_path, project, kind, title, status, updated, tags, sha256, body)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (rel_str, project, kind, title, status, updated, tags, sha, body),
        )
        conn.execute(
            """
            INSERT INTO docs_fts (rel_path, project, kind, title, tags, body)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            (rel_str, project, kind, title, tags, body),
        )
        doc_count += 1

        if kind == "adr":
            adr_id = str(meta.get("id", md.stem.split("-", 1)[0]))
            date = str(meta.get("date", updated))
            conn.execute(
                """
                INSERT INTO decisions (adr_id, project, title, status, date, rel_path)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (adr_id, project, title, status, date, rel_str),
            )
            adr_count += 1

        if kind == "overview":
            sections = split_sections(body)
            mapping = {
                "Current Objectives": "objective",
                "Unresolved Issues": "issue",
                "Next Actions": "next_action",
            }
            for heading, cat in mapping.items():
                if heading in sections:
                    for state, item_text in parse_checklist_items(sections[heading]):
                        conn.execute(
                            """
                            INSERT INTO items (project, category, state, text, rel_path)
                            VALUES (?, ?, ?, ?, ?)
                            """,
                            (project, cat, state, item_text, rel_str),
                        )
                        item_count += 1

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    conn.executemany(
        "INSERT INTO meta (key, value) VALUES (?, ?)",
        [
            ("schema_version", SCHEMA_VERSION),
            ("indexed_at", now),
            ("git_head", git_head_commit(root)),
            ("projects_dir", rel_display(projects_dir, root)),
            ("documents", str(doc_count)),
            ("decisions", str(adr_count)),
            ("items", str(item_count)),
        ],
    )
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE);")
    conn.close()

    for suffix in ("-wal", "-shm"):
        sidecar = memory_dir / f"index.sqlite{suffix}"
        if sidecar.exists():
            sidecar.unlink()
        tmp_sidecar = memory_dir / f"index.sqlite.tmp{suffix}"
        if tmp_sidecar.exists():
            tmp_sidecar.unlink()

    tmp_db.replace(db_path)

    print(
        f"Indexed {doc_count} documents, {adr_count} ADRs, {item_count} tracked items "
        f"from {rel_display(projects_dir, root)} -> {rel_display(db_path, root)}"
    )
    return 0


def open_ro(db_path: pathlib.Path) -> sqlite3.Connection:
    if not db_path.exists():
        raise SystemExit(f"Index not found at {db_path}. Run: python3 tools/memory.py index")
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def sanitize_fts_query(raw: str) -> str:
    """Quote tokens containing FTS5 special characters (such as hyphens) safely."""
    tokens = raw.strip().split()
    if not tokens:
        return '""'
    out: list[str] = []
    for tok in tokens:
        if tok in ("AND", "OR", "NOT") or (tok.startswith('"') and tok.endswith('"')):
            out.append(tok)
        elif re.search(r"[^A-Za-z0-9_*]", tok):
            escaped = tok.replace('"', '""')
            out.append(f'"{escaped}"')
        else:
            out.append(tok)
    return " ".join(out)


def cmd_search(args: argparse.Namespace) -> int:
    _, _, _, db_path = resolve_paths(args)
    conn = open_ro(db_path)
    sql = """
        SELECT rel_path, project, kind, title,
               snippet(docs_fts, 5, '[', ']', '...', 18) AS snippet,
               bm25(docs_fts) AS rank
        FROM docs_fts
        WHERE docs_fts MATCH ?
    """
    query = sanitize_fts_query(args.query)
    params: list[Any] = [query]
    if args.project:
        sql += " AND project = ?"
        params.append(args.project)
    if args.kind:
        sql += " AND kind = ?"
        params.append(args.kind)
    sql += " ORDER BY rank LIMIT ?"
    params.append(args.limit)

    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.OperationalError:
        escaped = args.query.replace('"', '""')
        params[0] = f'"{escaped}"'
        rows = conn.execute(sql, params).fetchall()
    conn.close()

    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return 0
    if not rows:
        print("No matches.")
        return 0
    for r in rows:
        print(f"[{r['project']}] ({r['kind']}) {r['title']} — {r['rel_path']}")
        print(f"  {r['snippet']}")
    return 0


def strip_leading_h1(body: str) -> str:
    """Remove a leading Markdown H1 heading and surrounding blank lines."""
    lines = body.strip().splitlines()
    if lines and lines[0].startswith("# "):
        lines = lines[1:]
    return "\n".join(lines).strip()


def load_operating_preferences(
    conn: sqlite3.Connection, project: str
) -> list[tuple[str, str, str]]:
    """Load optional (label, rel_path, content) working preference docs if configured."""
    if not PREFERENCES_PROJECT or project != PREFERENCES_PROJECT:
        return []
    prefs: list[tuple[str, str, str]] = []
    for filename, label in PREFERENCE_DOCS:
        row = conn.execute(
            "SELECT rel_path, body FROM documents WHERE project = ? AND rel_path LIKE ?",
            (project, f"%/{project}/{filename}"),
        ).fetchone()
        if row:
            content = strip_leading_h1(row["body"])
            if content:
                prefs.append((label, row["rel_path"], content))
    return prefs


def cmd_status(args: argparse.Namespace) -> int:
    _, _, _, db_path = resolve_paths(args)
    conn = open_ro(db_path)
    sql = "SELECT project, category, state, text, rel_path FROM items"
    params: list[Any] = []
    if args.project:
        sql += " WHERE project = ?"
        params.append(args.project)
    sql += " ORDER BY project, category, id"
    rows = conn.execute(sql, params).fetchall()
    os_prefs = (
        load_operating_preferences(conn, PREFERENCES_PROJECT)
        if PREFERENCES_PROJECT and (not args.project or args.project == PREFERENCES_PROJECT)
        else []
    )
    conn.close()

    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return 0

    grouped: dict[str, dict[str, list[sqlite3.Row]]] = {}
    for r in rows:
        grouped.setdefault(r["project"], {}).setdefault(r["category"], []).append(r)
    if PREFERENCES_PROJECT and args.project == PREFERENCES_PROJECT and os_prefs and PREFERENCES_PROJECT not in grouped:
        grouped[PREFERENCES_PROJECT] = {}

    labels = {
        "objective": "Current Objectives",
        "issue": "Unresolved Issues",
        "next_action": "Next Actions",
    }
    for proj in sorted(grouped):
        print(f"=== {proj} ===")
        for cat in ("objective", "issue", "next_action"):
            entries = grouped[proj].get(cat, [])
            print(f"  {labels[cat]} ({len(entries)}):")
            for e in entries:
                mark = "x" if e["state"] == "done" else " "
                print(f"    - [{mark}] {e['text']}")
        if PREFERENCES_PROJECT and proj == PREFERENCES_PROJECT and os_prefs:
            print("  Working Preferences:")
            for label, rel_path, content in os_prefs:
                print(f"    {label} ({rel_path}):")
                for line in content.splitlines():
                    if line.strip():
                        print(f"      {line}")
    return 0


def cmd_adrs(args: argparse.Namespace) -> int:
    _, _, _, db_path = resolve_paths(args)
    conn = open_ro(db_path)
    sql = "SELECT adr_id, project, title, status, date, rel_path FROM decisions WHERE 1=1"
    params: list[Any] = []
    if args.project:
        sql += " AND project = ?"
        params.append(args.project)
    if args.status:
        sql += " AND status = ?"
        params.append(args.status)
    sql += " ORDER BY project, adr_id"
    rows = conn.execute(sql, params).fetchall()
    conn.close()

    if args.json:
        print(json.dumps([dict(r) for r in rows], indent=2))
        return 0
    for r in rows:
        print(f"{r['adr_id']} | {r['project']} | {r['status']} | {r['date']} | {r['title']} ({r['rel_path']})")
    return 0


def cmd_export_context(args: argparse.Namespace) -> int:
    _, _, _, db_path = resolve_paths(args)
    conn = open_ro(db_path)
    docs = conn.execute(
        "SELECT rel_path, kind, title, status, updated, body FROM documents WHERE project = ? ORDER BY kind, rel_path",
        (args.project,),
    ).fetchall()
    items = conn.execute(
        "SELECT category, state, text FROM items WHERE project = ? AND state = 'open' ORDER BY category, id",
        (args.project,),
    ).fetchall()
    adrs = conn.execute(
        "SELECT adr_id, title, status, date FROM decisions WHERE project = ? ORDER BY adr_id",
        (args.project,),
    ).fetchall()
    os_prefs = load_operating_preferences(conn, args.project)
    conn.close()

    if not docs:
        raise SystemExit(f"Unknown project: {args.project}")

    print(f"# Context Brief: {args.project}\n")
    overview = next((doc["body"] for doc in docs if doc["kind"] == "overview"), "")
    summary = split_sections(overview).get("Summary", "").split("\n\n")[0]
    if summary:
        print(f"## Current State\n{summary}\n")
    print("## ADRs")
    for a in adrs:
        print(f"- {a['adr_id']} ({a['status']}, {a['date']}): {a['title']}")
    for cat, label in (("objective", "Open Objectives"), ("issue", "Unresolved Issues"), ("next_action", "Next Actions")):
        print(f"\n## {label}")
        for it in items:
            if it["category"] == cat:
                print(f"- [ ] {it['text']}")
    if os_prefs:
        print("\n## Working Preferences")
        for label, rel_path, content in os_prefs:
            adjusted = re.sub(r"^## ", "#### ", content, flags=re.MULTILINE)
            print(f"\n### {label} (`{rel_path}`)\n{adjusted}")
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    root, projects_dir, _, db_path = resolve_paths(args)
    errors: list[str] = []

    required_domains = list(args.require_domain or [])
    if not required_domains:
        env_req = os.environ.get("SHARED_MEMORY_REQUIRED_DOMAINS", "").strip()
        if env_req:
            required_domains = [d.strip() for d in env_req.split(",") if d.strip()]

    discovered = discover_domains(projects_dir)
    domains_to_check = sorted(set(discovered) | set(required_domains))

    if not domains_to_check:
        errors.append(f"No project domains found under {rel_display(projects_dir, root)}")

    for domain in domains_to_check:
        ddir = projects_dir / domain
        if not ddir.is_dir():
            errors.append(f"Missing required domain directory: {rel_display(ddir, root)}")
            continue
        ov = ddir / "overview.md"
        hi = ddir / "history.md"
        dec = ddir / "decisions"
        if not ov.is_file():
            errors.append(f"Missing overview.md in {domain}")
        else:
            meta, body = parse_frontmatter(ov.read_text(encoding="utf-8"))
            if not meta.get("project"):
                errors.append(f"Missing frontmatter 'project' in {rel_display(ov, root)}")
            sections = split_sections(body)
            for req in REQUIRED_OVERVIEW_SECTIONS:
                if req not in sections:
                    errors.append(f"Missing '## {req}' in {rel_display(ov, root)}")
        if not hi.is_file():
            errors.append(f"Missing history.md in {domain}")
        adr_files = sorted(dec.glob("*.md")) if dec.is_dir() else []
        if not adr_files:
            errors.append(f"Missing decisions/*.md in {domain}")
        else:
            for adr in adr_files:
                meta, _ = parse_frontmatter(adr.read_text(encoding="utf-8"))
                status = str(meta.get("status", "")).strip()
                if not meta.get("id"):
                    errors.append(f"Missing frontmatter 'id' in {rel_display(adr, root)}")
                if status not in VALID_ADR_STATUSES:
                    errors.append(
                        f"Invalid or missing ADR status '{status}' in {rel_display(adr, root)} "
                        f"(expected one of {', '.join(VALID_ADR_STATUSES)})"
                    )

    # Secret hygiene scan across all markdown files in repository
    for md in sorted(root.rglob("*.md")):
        if ".git" in md.parts or ".memory" in md.parts:
            continue
        text = md.read_text(encoding="utf-8")
        for label, pat in SECRET_PATTERNS:
            if pat.search(text):
                errors.append(f"Potential secret ({label}) detected in {rel_display(md, root)}")

    # Verify SQLite index exists and matches current Markdown hashes
    if not db_path.exists():
        errors.append(f"SQLite index missing at {rel_display(db_path, root)}")
    else:
        conn = open_ro(db_path)
        indexed = {
            r["rel_path"]: r["sha256"]
            for r in conn.execute("SELECT rel_path, sha256 FROM documents").fetchall()
        }
        conn.close()
        current_files = sorted(projects_dir.rglob("*.md"))
        current_map = {
            rel_display(p, root): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in current_files
        }
        if indexed != current_map:
            errors.append("SQLite index is stale compared to Markdown files; run 'index'")

    if errors:
        for e in errors:
            print(f"FAIL: {e}", file=sys.stderr)
        return 1

    print(
        f"OK: All {len(domains_to_check)} domain(s) under {rel_display(projects_dir, root)} valid, "
        "ADR metadata valid, secret scan clean, SQLite index fresh."
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Shared Markdown + Git + SQLite FTS5 project memory CLI")
    parser.add_argument("--root", help="Override memory repository root (default: repo root or SHARED_MEMORY_ROOT)")
    parser.add_argument(
        "--projects-dir",
        help="Override projects directory (default: projects/ if populated, else examples/projects/)",
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_idx = sub.add_parser("index", help="Rebuild SQLite FTS5 index from Markdown files")
    p_idx.set_defaults(func=cmd_index)

    p_search = sub.add_parser("search", help="Full-text search across project memory")
    p_search.add_argument("query", help="FTS5 search query")
    p_search.add_argument("--project", help="Filter by project slug")
    p_search.add_argument("--kind", choices=("overview", "history", "adr", "note"))
    p_search.add_argument("--limit", type=int, default=10)
    p_search.add_argument("--json", action="store_true")
    p_search.set_defaults(func=cmd_search)

    p_status = sub.add_parser("status", help="Show objectives, issues, and next actions")
    p_status.add_argument("--project", help="Filter by project slug")
    p_status.add_argument("--json", action="store_true")
    p_status.set_defaults(func=cmd_status)

    p_adrs = sub.add_parser("adrs", help="List Architecture Decision Records")
    p_adrs.add_argument("--project", help="Filter by project slug")
    p_adrs.add_argument("--status", choices=VALID_ADR_STATUSES)
    p_adrs.add_argument("--json", action="store_true")
    p_adrs.set_defaults(func=cmd_adrs)

    p_exp = sub.add_parser("export-context", help="Export compact context brief for a project")
    p_exp.add_argument("--project", required=True, help="Project slug")
    p_exp.set_defaults(func=cmd_export_context)

    p_chk = sub.add_parser("check", help="Validate structure, ADR metadata, secret hygiene, and index freshness")
    p_chk.add_argument(
        "--require-domain",
        action="append",
        help="Require a specific project domain slug to exist (repeatable)",
    )
    p_chk.set_defaults(func=cmd_check)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
