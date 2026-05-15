#!/usr/bin/env python3
from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Prompt wrapper for start.py debugger compliance detector.')
    parser.add_argument('--root', default=str(Path(__file__).resolve().parents[2]))
    parser.add_argument('--output', default='logs/startpy_debugger_compliance.txt')
    parser.add_argument('targets', nargs='*')
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    root = Path(args.root).resolve()
    output = Path(args.output)
    if not output.is_absolute():
        output = root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    script = root / 'vendor' / 'claude' / 'check_startpy_debugger_compliance.py'
    if not script.exists():
        output.write_text(f'ERROR: missing detector script {script}\n', encoding='utf-8')
        print(output.read_text(encoding='utf-8'), end='')
        return 127
    targets = [Path(t).resolve() if Path(t).is_absolute() else (root / t).resolve() for t in (args.targets or [])]
    if not targets:
        targets = [root / 'prompt_app.py']
    chunks: list[str] = []
    worst = 0
    for target in targets:
        if not target.exists() or target.suffix.lower() != '.py':
            continue
        cmd = [sys.executable, str(script), str(target)]
        completed = subprocess.run(cmd, cwd=str(root), text=True, encoding='utf-8', errors='replace', stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False)
        worst = max(worst, int(completed.returncode or 0))
        chunks.append(f'===== {target.relative_to(root) if target.is_relative_to(root) else target} rc={completed.returncode} =====\n{completed.stdout}\n')
    if not chunks:
        chunks.append('ERROR: no Python target files found for start.py debugger compliance detector\n')
        worst = max(worst, 1)
    text = ''.join(chunks)
    output.write_text(text, encoding='utf-8')
    print(text, end='')
    return 0 if worst == 0 else 1


if __name__ == '__main__':
    raise SystemExit(main(sys.argv[1:]))
