#!/usr/bin/env python3
from __future__ import annotations
import argparse
import ast
from pathlib import Path

SKIP_PARTS={'.git','__pycache__','.mypy_cache','.ruff_cache','node_modules','vendor'}
SYMBOL_TYPES=(ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)

def iter_targets(root: Path, raw: list[str]) -> list[Path]:
    if raw:
        return [Path(x).resolve() if Path(x).is_absolute() else (root / x).resolve() for x in raw]
    out=[]
    for p in sorted(root.rglob('*.py')):
        try: parts=p.relative_to(root).parts
        except ValueError: continue
        if any(part in SKIP_PARTS for part in parts): continue
        out.append(p.resolve())
    return out

def scan_file(path: Path, threshold: int) -> list[dict[str, object]]:
    src=path.read_text(encoding='utf-8', errors='replace')
    tree=ast.parse(src, filename=str(path))
    parent_by_id: dict[int, str] = {}
    class_stack: list[str] = []
    rows: list[dict[str, object]] = []

    class Visitor(ast.NodeVisitor):
        def visit_ClassDef(self, node: ast.ClassDef) -> None:
            parent='.'.join(class_stack)
            rows.append(row(node, 'class', parent, threshold))
            class_stack.append(node.name)
            self.generic_visit(node)
            class_stack.pop()
        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            rows.append(row(node, 'def', '.'.join(class_stack), threshold))
            self.generic_visit(node)
        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            rows.append(row(node, 'def', '.'.join(class_stack), threshold))
            self.generic_visit(node)
    def row(node: ast.AST, kind: str, parent: str, threshold: int) -> dict[str, object]:
        start=int(getattr(node, 'lineno', 0) or 0)
        end=int(getattr(node, 'end_lineno', start) or start)
        count=max(1, end-start+1)
        return {'kind': kind, 'name': getattr(node, 'name', '<anonymous>'), 'parent': parent, 'line': start, 'lines': count, 'flag': count > threshold}
    Visitor().visit(tree)
    rows.sort(key=lambda r: int(r.get('line') or 0))
    return rows

def main() -> int:
    ap=argparse.ArgumentParser(description='Prompt-compatible AST inventory / long-symbol detector')
    ap.add_argument('--root', default='.')
    ap.add_argument('--output', default='logs/astscan.txt')
    ap.add_argument('--threshold', type=int, default=50)
    ap.add_argument('targets', nargs='*')
    ns=ap.parse_args()
    root=Path(ns.root).resolve(); output=Path(ns.output); output=output if output.is_absolute() else root/output
    files=iter_targets(root, ns.targets)
    lines=[]; total=0; flagged=0
    for path in files:
        try:
            rows=scan_file(path, ns.threshold)
            total+=len(rows)
            bad=[r for r in rows if r.get('flag')]
            flagged+=len(bad)
            try: rel=path.relative_to(root)
            except ValueError: rel=path
            lines.append(f'File: {rel}')
            lines.append(f'Total symbols: {len(rows)}  |  Over {ns.threshold} lines: {len(bad)}')
            for r in bad:
                parent=(str(r.get('parent') or '') + '.') if r.get('parent') else ''
                lines.append(f"  L{int(r.get('line') or 0):>5}  {int(r.get('lines') or 0):>4} lines  {r.get('kind')} {parent}{r.get('name')}")
            lines.append('')
        except Exception as exc:
            flagged+=1; lines.append(f'ERROR {path}: {type(exc).__name__}: {exc}')
    lines.insert(0, f'Findings: {flagged}')
    lines.insert(1, f'Files scanned: {len(files)}')
    lines.insert(2, f'Total symbols: {total}')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('\n'.join(lines).rstrip()+ '\n', encoding='utf-8')
    print('\n'.join(lines[:200]))
    return 1 if flagged else 0

if __name__ == '__main__':
    raise SystemExit(main())
