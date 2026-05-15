#!/usr/bin/env python3
from __future__ import annotations

"""AST scanner — prints classes, methods, and functions with line counts.

Supports one or more Python files. Large files are scanned with a single AST walk
instead of nested parent walks, so this route stays usable from start.py.
"""

import argparse
import ast
import json
from pathlib import Path
from typing import Any


def _walk_symbols(tree: ast.AST, threshold: int) -> list[dict[str, Any]]:
    results: list[dict[str, Any]] = []

    def visit(node: ast.AST, parent: str = "") -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            start = int(getattr(node, "lineno", 0) or 0)
            end = int(getattr(node, "end_lineno", start) or start)
            count = max(1, end - start + 1)
            kind = "class" if isinstance(node, ast.ClassDef) else "def"
            results.append({
                "kind": kind,
                "name": str(getattr(node, "name", "")),
                "parent": parent,
                "line": start,
                "lines": count,
                "flag": count > threshold,
            })
            next_parent = str(getattr(node, "name", "")) if isinstance(node, ast.ClassDef) else parent
        else:
            next_parent = parent
        for child in ast.iter_child_nodes(node):
            visit(child, next_parent)

    visit(tree)
    results.sort(key=lambda row: (int(row.get("line", 0) or 0), str(row.get("name", ""))))
    return results


def scan(path: Path, threshold: int = 50) -> dict[str, Any]:
    src = path.read_text(encoding="utf-8", errors="replace")
    tree = ast.parse(src, filename=str(path))
    results = _walk_symbols(tree, threshold)
    return {
        "file": str(path),
        "line_count": len(src.splitlines()),
        "symbol_count": len(results),
        "long_count": sum(1 for row in results if row.get("flag")),
        "symbols": results,
    }


def render_report(scans: list[dict[str, Any]], threshold: int) -> str:
    lines: list[str] = []
    total_symbols = sum(int(scan.get("symbol_count", 0) or 0) for scan in scans)
    total_long = sum(int(scan.get("long_count", 0) or 0) for scan in scans)
    lines.append("AST SCAN REPORT")
    lines.append("===============")
    lines.append("")
    lines.append(f"Files scanned: {len(scans)}")
    lines.append(f"Total symbols: {total_symbols}")
    lines.append(f"Over {threshold} lines: {total_long}")
    for scan in scans:
        lines.append("")
        lines.append(f"File: {scan['file']}")
        lines.append(f"Lines: {scan['line_count']}  Symbols: {scan['symbol_count']}  Over {threshold}: {scan['long_count']}")
        for row in scan.get("symbols", []):
            marker = "  *** LONG ***" if row.get("flag") else ""
            parent = f"{row['parent']}." if row.get("parent") else ""
            lines.append(f"  L{int(row['line']):>5}  {int(row['lines']):>4} lines  {row['kind']} {parent}{row['name']}{marker}")
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("files", nargs="+", help="Python file(s) to scan")
    parser.add_argument("--threshold", type=int, default=50)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    scans: list[dict[str, Any]] = []
    errors: list[str] = []
    for raw in args.files:
        path = Path(raw)
        if path.is_dir():
            targets = sorted(item for item in path.rglob("*.py") if "__pycache__" not in item.parts and "vendor" not in item.parts)
        else:
            targets = [path]
        for target in targets:
            try:
                scans.append(scan(target, args.threshold))
            except Exception as error:
                errors.append(f"{target}: {type(error).__name__}: {error}")

    if args.json:
        print(json.dumps({"scans": scans, "errors": errors}, indent=2))
    else:
        print(render_report(scans, args.threshold), end="")
        if errors:
            print("\nERRORS:")
            for error in errors:
                print(f"  {error}")
    return 1 if errors else 0


if __name__ == "__main__":
    raise SystemExit(main())
