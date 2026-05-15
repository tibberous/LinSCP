#!/usr/bin/env python3
"""FlatLine/CutiePy debugger contract detector.

This detector is intentionally verbose. It is for LLM/manual review, not for
blind search-and-replace. It enforces the handbook rule that launcher and child
must share one debugger contract: matching env vars, matching DB path, matching
heartbeat source, and no legacy source names such as main.py/your_child.py.

Handbook references:
- vendor/claude/handbook.txt#debugger-surfaces
- vendor/claude/handbook.txt#phase-verify
- vendor/claude/handbook.txt#never-hide-evidence
- CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md
"""
from __future__ import annotations

import argparse
import ast
import re
import sys
from dataclasses import dataclass
from pathlib import Path

BAD_SOURCES = {"main.py", "your_child.py"}
LEGACY_ALLOWED_ALIASES = {"TRIO", "PYENCODER", "FLATLINE"}
CANONICAL_PREFIX = "CUTIEPY"
CANONICAL_SOURCE = "cutiepy.py"

SKIP_DIRS = {".git", "__pycache__", ".mypy_cache", ".ruff_cache", "node_modules", "vendor/vulture"}


@dataclass
class Finding:
    path: Path
    line: int
    code: str
    message: str
    fix: str
    handbook: str

    def render(self, root: Path) -> str:
        try:
            rel = self.path.relative_to(root)
        except ValueError:
            rel = self.path
        return (
            f"{rel}:{self.line}: {self.code}: {self.message}\n"
            f"    Handbook: {self.handbook}\n"
            f"    Fix: {self.fix}\n"
        )


def iter_py(root: Path):
    if root.is_file():
        if root.suffix == ".py":
            yield root
        return
    for path in root.rglob("*.py"):
        rel = path.relative_to(root).as_posix()
        if any(part in rel.split("/") for part in SKIP_DIRS):
            continue
        if rel.startswith("vendor/vulture/"):
            continue
        yield path


def safe_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def literal_strings(path: Path, text: str):
    try:
        tree = ast.parse(text, filename=str(path))
    except SyntaxError:
        return []
    rows = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            rows.append((int(getattr(node, "lineno", 1) or 1), node.value))
    return rows


def scan_file(root: Path, path: Path) -> list[Finding]:
    text = safe_text(path)
    findings: list[Finding] = []
    rel = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.as_posix()
    strings = literal_strings(path, text)

    for line, value in strings:
        if value in BAD_SOURCES and 'for value in (' not in text[max(0, text.find(repr(value))-120):text.find(repr(value))+160]:
            findings.append(Finding(
                path, line, "DBG-SOURCE-001",
                f"Debugger/heartbeat source literal {value!r} is not canonical for CutiePy.",
                f"Use {CANONICAL_SOURCE!r} or a shared primaryChildSourceName()/debugger_source_name() helper. "
                "The parent polls one source; if the child writes another source, the debugger appears disconnected.",
                "vendor/claude/handbook.txt#never-hide-evidence; CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#source-name-contract",
            ))
        if value == "pyencoder.py" and "pyencoder" not in rel.lower() and 'for value in (' not in text[max(0, text.find(repr(value))-120):text.find(repr(value))+160]:
            findings.append(Finding(
                path, line, "DBG-SOURCE-002",
                "PyEncoder source literal found in non-PyEncoder CutiePy code.",
                "Use the project source helper. Legacy aliases may exist only as compatibility env names, not as heartbeat row sources.",
                "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#legacy-aliases",
            ))

    if rel == "start.py":
        required_env = [
            "CUTIEPY_DEBUGGER_ENABLED", "CUTIEPY_DEBUGGER_HOST", "CUTIEPY_DEBUGGER_PORT",
            "CUTIEPY_DEBUGGER_TOKEN", "CUTIEPY_DEBUGGER_SOURCE", "CUTIEPY_DEBUGGER_DB",
        ]
        for name in required_env:
            if name not in text:
                findings.append(Finding(
                    path, 1, "DBG-ENV-001",
                    f"start.py does not set required debugger env var {name}.",
                    "Set the complete CutiePy debugger env contract before launching the child: enabled, host, port, token, source, and DB path.",
                    "vendor/claude/handbook.txt#debugger-surfaces; CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#environment-contract",
                ))
        for prefix in LEGACY_ALLOWED_ALIASES:
            if f"{prefix}_DEBUGGER_SOURCE" not in text and f"{{_prefix}}_DEBUGGER_SOURCE" not in text:
                findings.append(Finding(
                    path, 1, "DBG-ENV-002",
                    f"start.py does not set compatibility alias {prefix}_DEBUGGER_SOURCE.",
                    "Set legacy aliases to the same values as CUTIEPY_DEBUGGER_* so old child/client code cannot silently disconnect.",
                    "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#legacy-aliases",
                ))
        if "ReadUnprocessedHeartbeatRows(primaryChildSourceName()" in text and "main.py" not in text:
            findings.append(Finding(
                path, 1, "DBG-POLL-001",
                "Parent appears to poll only one heartbeat source with no legacy-source fallback.",
                "Poll canonical source first, but include read-only legacy aliases like main.py/pyencoder.py/trio.py during transition so old rows are visible.",
                "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#source-name-contract",
            ))

    if rel == "classes/_debugger.py":
        for prefix in ("CUTIEPY", "TRIO", "PYENCODER", "FLATLINE"):
            if f"{prefix}" not in text:
                findings.append(Finding(
                    path, 1, "DBG-CLIENT-001",
                    f"child debugger client does not mention/read {prefix}_DEBUGGER_* namespace.",
                    "The child bridge must read all supported prefixes; the parent should set all of them to identical values.",
                    "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#environment-contract",
                ))
        if "CANONICAL_CHILD_SOURCE" not in text or CANONICAL_SOURCE not in text:
            findings.append(Finding(
                path, 1, "DBG-CLIENT-002",
                "child debugger client does not define canonical CutiePy source.",
                "Define a single canonical child source and use it for heartbeat/fault/process rows.",
                "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#source-name-contract",
            ))

    # Regex catches env reads in generated strings and f-strings that AST literal scan misses.
    for match in re.finditer(r"(?:PYENCODER|TRIO)_DEBUGGER_[A-Z_]+", text):
        line = text.count("\n", 0, match.start()) + 1
        token = match.group(0)
        if "compat" not in text[max(0, match.start()-120):match.start()+160].lower() and "alias" not in text[max(0, match.start()-120):match.start()+160].lower():
            findings.append(Finding(
                path, line, "DBG-LEGACY-001",
                f"Legacy debugger env token {token} appears without local compatibility explanation.",
                "Use CUTIEPY_DEBUGGER_* as canonical. Legacy TRIO/PYENCODER reads are allowed only in a documented compatibility helper.",
                "CUTIEPY_V133_DEBUGGER_ENV_CONTRACT_WHITEPAPER.md#legacy-aliases",
            ))

    return findings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Detect debugger env/source contract drift.")
    parser.add_argument("paths", nargs="*", default=["."], help="Files or directories to scan")
    parser.add_argument("--root", default=".", help="Project root for relative rendering")
    parser.add_argument("--output", default="", help="Optional report output path")
    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    targets = [Path(item).resolve() if Path(item).is_absolute() else (root / item).resolve() for item in args.paths]
    findings: list[Finding] = []
    scanned = 0
    for target in targets:
        for path in iter_py(target):
            scanned += 1
            findings.extend(scan_file(root, path.resolve()))
    lines = [f"debugger-contract detector scanned={scanned} findings={len(findings)}"]
    lines.extend(finding.render(root).rstrip() for finding in findings)
    report = "\n".join(lines) + "\n"
    print(report, end="")
    if args.output:
        Path(args.output).parent.mkdir(parents=True, exist_ok=True)
        Path(args.output).write_text(report, encoding="utf-8")
    return 1 if findings else 0


if __name__ == "__main__":
    raise SystemExit(main())
