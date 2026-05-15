#!/usr/bin/env python3
from __future__ import annotations
import ast
import sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding
from vendor.claude.detector_runtime import InsertDebuggerException

ALLOWED_RECURSIVE_FUNCTIONS = {'decorateContextMenu', 'normalize', '_chatMergeSettings', 'visit', 'dfs'}


def _scan(path: Path, lines: list[str], tree: ast.AST) -> list[tuple[int, str, str]]:
    rows: list[tuple[int, str, str]] = []
    for func in [n for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]:
        if 'recursive' in func.name.lower() or func.name in ALLOWED_RECURSIVE_FUNCTIONS:
            continue
        for node in ast.walk(func):
            if node is func:
                continue
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == func.name:
                lineno = getattr(node, 'lineno', 0) or 0
                line = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ''
                if 'recursion-ok' not in line:
                    rows.append((lineno, 'DIRECT_RECURSION', f'{func.name}: {line[:220]}'))
    return rows


class RecursionDetector(Detector):
    NAME = 'recursion'
    VERSION = '2.0.0'
    REPORT_HEADER = 'RECURSION DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/recursion.txt'

    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        return [
            Finding(path, lineno, 0, 'HIGH', rule, msg, lines[lineno - 1].strip() if 0 < lineno <= len(lines) else '')
            for lineno, rule, msg in _scan(path, lines, tree)
        ]


if __name__ == '__main__':
    RecursionDetector.main()
