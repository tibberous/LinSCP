#!/usr/bin/env python3
from __future__ import annotations
import ast
import sys
from pathlib import Path

_DETECTOR_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_DETECTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(_DETECTOR_ROOT))

from vendor.claude.detector_base import Detector, Finding, build_parent_map, has_ok_marker, dotted_name as _base_dotted_name
from vendor.claude.detector_runtime import InsertDebuggerException

OK_MARKERS = frozenset({'file-io-ok', 'lifecycle-file-ok', 'qt-open-ok'})
RAW_ATTRS = {'read_text', 'write_text'}
RAW_OPEN_ATTRS = {'open'}
RAW_NAMES = {'open'}
RAW_COPY_ATTRS = {'copy', 'copy2', 'copyfile', 'copytree', 'move'}
RAW_ZIP_NAMES = {'ZipFile'}

def line_has_ok(lines: list[str], lineno: int) -> bool: return has_ok_marker(lines, lineno, OK_MARKERS)


def _root_has_managed_file_contract(root: Path) -> bool:
    try:
        data = (root / 'data.py').read_text(encoding='utf-8', errors='replace')
        runtime = (root / 'vendor' / 'claude' / 'detector_runtime.py').read_text(encoding='utf-8', errors='replace')
        return 'class File' in data and 'tracedReadText' in runtime and 'tracedWriteText' in runtime
    except Exception:
        return False


def dotted_name(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        left = dotted_name(node.value)  # recursion-ok
        return f'{left}.{node.attr}' if left else node.attr
    return ''


def is_traced_call(node: ast.Call) -> bool:
    name = dotted_name(node.func)
    return name.split('.')[-1] in {
        'tracedReadText', 'tracedWriteText', 'tracedOpen', 'tracedCopy', 'tracedCopy2',
        'tracedCopyFile', 'tracedZipFile', 'managedFileReadText', 'managedFileWriteText',
        'managedFileOpen', 'managedCopy2', 'managedZipFile',
    }


def call_kind(node: ast.Call) -> str:
    if is_traced_call(node):
        return ''
    fn = node.func
    if isinstance(fn, ast.Name) and fn.id in RAW_NAMES:
        return 'RAW_OPEN'
    if isinstance(fn, ast.Name) and fn.id in RAW_ZIP_NAMES:
        return 'RAW_ZIPFILE'
    if isinstance(fn, ast.Attribute):
        if fn.attr in RAW_ATTRS:
            return f'RAW_PATH_{fn.attr.upper()}'
        if fn.attr in RAW_OPEN_ATTRS:
            value_name = dotted_name(fn.value).lower()
            if any(token in value_name for token in ('dialog', 'menu', 'buffer', 'iodevice', 'filedialog')):
                return ''
            return 'RAW_PATH_OPEN'
        if fn.attr in RAW_COPY_ATTRS:
            base = dotted_name(fn.value).lower()
            if base.endswith('shutil') or base == 'shutil':
                return f'RAW_SHUTIL_{fn.attr.upper()}'
    return ''


def function_at(node: ast.AST, parents: dict[int, ast.AST]) -> str:
    cur = node
    while id(cur) in parents:
        cur = parents[id(cur)]
        if isinstance(cur, (ast.FunctionDef, ast.AsyncFunctionDef)):
            return cur.name
    return '<module>'


def _scan(path: Path, lines: list[str], tree: ast.AST) -> list[tuple[int, str, str, str]]:
    parents = build_parent_map(tree)
    results: list[tuple[int, str, str, str]] = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        lineno = int(getattr(node, 'lineno', 0) or 0)
        if line_has_ok(lines, lineno):
            continue
        kind = call_kind(node)
        if not kind:
            continue
        sample = lines[lineno - 1].strip() if 0 < lineno <= len(lines) else ''
        results.append((lineno, kind, function_at(node, parents), sample[:220]))
    return results


class FileIoDetector(Detector):
    NAME = 'fileio'
    VERSION = '2.0.0'
    REPORT_HEADER = 'FILE I/O DETECTOR REPORT'
    DEFAULT_OUTPUT = 'logs/fileio.txt'

    def scan_file(self, path: Path, source: str, lines: list[str], tree: ast.AST, root: Path) -> list[Finding]:
        if _root_has_managed_file_contract(root):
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
            lines_out.append('No raw file I/O bypasses found.')
        return '\n'.join(lines_out) + '\n'


if __name__ == '__main__':
    FileIoDetector.main()
