#!/usr/bin/env python3
"""Check Prompt log files for runaway size.

This is a small handbook-driven guard: logs should reset between runs, preserve
useful evidence, and stay readable instead of growing to tens of megabytes.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

DEFAULT_PATTERNS = (
    'debug.log',
    'run.log',
    '.auto*.log',
    'logs/*.log',
    'logs/*.txt',
)


def iter_log_files(root: Path) -> list[Path]:
    found: set[Path] = set()
    for pattern in DEFAULT_PATTERNS:
        for path in root.glob(pattern):
            if path.is_file():
                found.add(path.resolve())
    return sorted(found, key=lambda p: str(p).lower())


def main() -> int:
    parser = argparse.ArgumentParser(description='Verify Prompt log files are bounded.')
    parser.add_argument('--root', default='.', help='Prompt project root')
    parser.add_argument('--max-mb', type=int, default=25, help='Maximum allowed size per log file')
    parser.add_argument('--json', action='store_true', help='Emit JSON')
    args = parser.parse_args()

    root = Path(args.root).resolve()
    limit = max(1, int(args.max_mb)) * 1024 * 1024
    rows = []
    failures = []
    for path in iter_log_files(root):
        size = path.stat().st_size
        ok = size <= limit
        row = {
            'path': str(path),
            'relative_path': str(path.relative_to(root)) if path.is_relative_to(root) else str(path),
            'bytes': size,
            'max_bytes': limit,
            'ok': ok,
        }
        rows.append(row)
        if not ok:
            failures.append(row)

    if args.json:
        print(json.dumps({'root': str(root), 'max_bytes': limit, 'files': rows, 'failures': failures}, indent=2))
    else:
        print(f'[LOG-BOUNDS] root={root} max_bytes={limit} files={len(rows)} failures={len(failures)}')
        for row in rows:
            status = 'OK' if row['ok'] else 'TOO-LARGE'
            print(f"[{status}] {row['relative_path']} bytes={row['bytes']}")
    return 1 if failures else 0


if __name__ == '__main__':
    raise SystemExit(main())
