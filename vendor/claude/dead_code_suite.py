#!/usr/bin/env python3
from __future__ import annotations
import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
from vendor.claude.dead_code import find_dead

SKIP_PARTS={'.git','__pycache__','.mypy_cache','.ruff_cache','node_modules','vendor'}

def targets(root: Path, raw: list[str]) -> list[Path]:
    if raw:
        return [Path(x).resolve() if Path(x).is_absolute() else (root / x).resolve() for x in raw]
    out=[]
    for p in sorted(root.rglob('*.py')):
        try: parts=p.relative_to(root).parts
        except ValueError: continue
        if any(part in SKIP_PARTS for part in parts): continue
        out.append(p.resolve())
    return out

def main() -> int:
    ap=argparse.ArgumentParser()
    ap.add_argument('--root', default='.')
    ap.add_argument('--output', default='logs/deadcode.txt')
    ap.add_argument('--threshold', type=int, default=1)
    ap.add_argument('--include-private', action='store_true')
    ap.add_argument('targets', nargs='*')
    ns=ap.parse_args()
    root=Path(ns.root).resolve(); output=Path(ns.output); output = output if output.is_absolute() else root/output
    files=targets(root, ns.targets)
    lines=[]; findings=0
    for path in files:
        try:
            rows=find_dead(path, min_lines=ns.threshold, include_private=ns.include_private)
            findings+=len(rows)
            if rows:
                rel=path.relative_to(root) if path.is_relative_to(root) else path
                lines.append(f'File: {rel}')
                for r in rows:
                    lines.append(f"  L{int(r.get('lineno') or 0):>5}  {int(r.get('lines') or 0):>4} lines  {r.get('name')}")
                lines.append('')
        except Exception as exc:
            findings+=1; lines.append(f'ERROR {path}: {type(exc).__name__}: {exc}')
    lines.insert(0, f'Findings: {findings}')
    lines.insert(1, f'Files scanned: {len(files)}')
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text('\n'.join(lines).rstrip()+ '\n', encoding='utf-8')
    print('\n'.join(lines[:200]))
    return 1 if findings else 0

if __name__ == '__main__':
    raise SystemExit(main())
