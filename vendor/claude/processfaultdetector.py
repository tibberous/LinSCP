#!/usr/bin/env python3
from __future__ import annotations
import ast
import sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding, build_parent_map, has_ok_marker, enclosing_function_name
from vendor.claude.detector_runtime import InsertDebuggerException

OK_MARKERS = frozenset({'process-fault-ok', 'phase-process-ok'})
REQUIRED = {'onError', 'onException', 'onFault'}

def line_has_ok(lines: list[str], lineno: int) -> bool: return has_ok_marker(lines, lineno, OK_MARKERS)


def chain_methods(node: ast.AST) -> tuple[bool, set[str]]:
    methods: list[str] = []
    found_process = False
    cur = node
    while isinstance(cur, ast.Call):
        fn = cur.func
        if isinstance(fn, ast.Attribute):
            methods.append(fn.attr)
            cur = fn.value
            continue
        if isinstance(fn, ast.Name) and fn.id == 'Process':
            found_process = True
        break
    return found_process, set(methods)


def function_at(node: ast.AST, parents: dict[int, ast.AST]) -> str: return enclosing_function_name(node, parents)


def _scan(path: Path, lines: list[str], tree: ast.AST) -> list[tuple[int, str, str, str, str]]:
    parents = build_parent_map(tree)
    results: list[tuple[int, str, str, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        fn = node.func
        if not (isinstance(fn, ast.Attribute) and fn.attr in {'spawn', 'start'}):
            continue
        lineno = int(getattr(node, 'lineno', 0) or 0)
        if line_has_ok(lines, lineno):
            continue
        found, methods = chain_methods(node)
        if not found:
            continue
        missing = sorted(REQUIRED - methods)
        if missing:
            sample = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ''
            results.append((lineno, 'MISSING_PROCESS_FAULT_CALLBACKS', function_at(node, parents), ','.join(missing), sample[:220]))
    return results


class ProcessFaultDetector(Detector):
    NAME = 'processfault'
    VERSION = '2.0.0'
    REPORT_HEADER = 'PROCESS FAULT DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/process_faults.txt'

    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        findings = []
        for lineno, rule, func, missing, sample in _scan(path, lines, tree):
            msg = f'missing={missing} [{func}]'
            findings.append(Finding(path, lineno, 0, 'HIGH', rule, msg, sample))
        return findings

    def render_report(self, root: Path, files: list[Path], findings: list[Finding]) -> str:
        import datetime
        lines_out = [
            self.REPORT_HEADER,
            '=' * len(self.REPORT_HEADER),
            f'Version: {self.VERSION}',
            '',
            f'Generated at: {datetime.datetime.now().isoformat(timespec="seconds")}',
            f'Root: {root}',
            f'Files scanned: {len(files)}',
            f'Findings: {len(findings)}',
            '',
        ]
        for f in findings:
            lines_out.append(f.render(root))
            if f.source:
                lines_out.append(f'  {f.source}')
            lines_out.append('')
        if not findings:
            lines_out.append('No process spawn fault callback gaps found.')
        return '\n'.join(lines_out) + '\n'


if __name__ == '__main__':
    ProcessFaultDetector.main()
