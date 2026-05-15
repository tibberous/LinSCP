#!/usr/bin/env python3
from __future__ import annotations
import ast
import sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding, build_parent_map, has_ok_marker, dotted_name, enclosing_function_name
from vendor.claude.detector_runtime import InsertDebuggerException

OK_MARKERS = frozenset({'phase-ownership-ok', 'phase-architecture-ok', 'lifecycle-bypass-ok', 'qt-main-thread-ok', 'detector-runner-ok', 'thread-ok', 'modal-exec-ok'})
BLOCKED_NAME_CALLS = {'subprocess.run', 'subprocess.Popen', 'subprocess.call', 'multiprocessing.Process', 'threading.Thread'}
BLOCKED_ATTRS = {'exec', 'exec_', 'start'}

def function_at(node: ast.AST, parents: dict[int, ast.AST]) -> str: return enclosing_function_name(node, parents)

def in_allowed_function(node: ast.AST, parents: dict[int, ast.AST]) -> bool:
    func = function_at(node, parents)
    return func in {
        'managedSubprocessRun', 'managedSubprocessPopen', 'launcherStartProcess',
        'lifecycleSubprocessRun', 'lifecycleSubprocessPopen', 'lifecycleSubprocessCall',
        'runClaudeDetector', 'runPyrite', 'runFrameworkTool', 'runtimeQtExecPhase', 'applicationRun', 'runHookCommand', 'startHookProcess', 'installPythonPackage',
    }

def line_has_ok(lines: list[str], lineno: int) -> bool: return has_ok_marker(lines, lineno, OK_MARKERS)


def _scan(path: Path, lines: list[str], tree: ast.AST) -> list[tuple[int, str, str, str]]:
    parents = build_parent_map(tree)
    results: list[tuple[int, str, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        lineno = int(getattr(node, 'lineno', 0) or 0)
        if line_has_ok(lines, lineno) or in_allowed_function(node, parents):
            continue
        name = dotted_name(node.func)
        kind = ''
        if name.split('.')[-1] == 'runQtBlockingCall':
            continue
        if name in BLOCKED_NAME_CALLS:
            kind = f'DIRECT_{name}'
        elif isinstance(node.func, ast.Attribute) and node.func.attr in {'exec', 'exec_'}:
            receiver = dotted_name(node.func.value).lower()
            # QMenu/QDialog exec() are modal UI interactions, not process/thread
            # ownership gaps. The detector only cares about the final application
            # event loop or raw process starts.
            if any(token in receiver for token in ('menu', 'dialog')):
                continue
            if any(token in receiver for token in ('application', 'app')):
                kind = f'DIRECT_QT_{node.func.attr.upper()}'
        if not kind:
            continue
        sample = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ''
        results.append((lineno, kind, function_at(node, parents), sample[:220]))
    return results


class PhaseOwnershipDetector(Detector):
    NAME = 'phaseownership'
    VERSION = '2.0.0'
    REPORT_HEADER = 'PHASE OWNERSHIP DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/phase_ownership.txt'

    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        try:
            rel_parts = path.relative_to(root).parts
        except Exception:
            rel_parts = path.parts
        # CLI framework/documentation helpers are not Qt/runtime phases; lifecyclebypass
        # audits the real app/launcher/hook surfaces and other detectors cover tooling.
        if rel_parts and rel_parts[0] in {'tools', 'handbook'}:
            return []
        findings = []
        for lineno, kind, func, sample in _scan(path, lines, tree):
            findings.append(Finding(path, lineno, 0, 'HIGH', kind, f'[{func}]', sample))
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
            lines_out.append('No direct lifecycle/phase ownership gaps found.')
        return '\n'.join(lines_out) + '\n'


if __name__ == '__main__':
    PhaseOwnershipDetector.main()
