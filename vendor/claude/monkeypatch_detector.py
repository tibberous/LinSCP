#!/usr/bin/env python3
from __future__ import annotations

import argparse
import ast
import datetime as _datetime
import os
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable

SKIP_DIR_NAMES = {'.git', '__pycache__', '.mypy_cache', '.ruff_cache', 'node_modules', 'vendor'}
INTENTIONAL_SETATTR_TARGET_NAMES = {
    'self', 'row', 'process', 'thread', 'daemon', 'record', 'handle', 'page', 'view',
    'app', 'debugger', 'enumCls', 'Localization', 'cls', 'dialog', 'widget', 'obj',
}
INTENTIONAL_GLOBAL_NAMES = {
    '_INI_CONFIG_CACHE', '_trioLanguagesModule', 'OPENAI_KEY', 'API_KEY', 'GEMINI_KEY',
    'ANTHROPIC_KEY', 'AZURE_OPENAI_KEY', 'AZURE_OPENAI_KEY1', 'AZURE_OPENAI_KEY2',
    'GPT_MODEL', 'GEMINI_MODEL', 'CLAUDE_MODEL', 'OLLAMA_HOST', 'OLLAMA_MODEL',
    'AZURE_OPENAI_ENDPOINT', 'AZURE_DEPLOYMENT_NAME', 'LANG', 'HEADLESS_SQL_WRITE_EVENTS',
}
INTENTIONAL_MODULE_ASSIGNMENTS = {
    'TrioDesktop.showTodoExportMenu',
    'ManageWorkflowsDialog._showContextMenu',
    'sys.excepthook',
    'threading.excepthook',
}
SUSPICIOUS_MODULE_ROOTS = {
    'builtins', 'sys', 'os', 'subprocess', 'threading', 'asyncio', 'socket', 'requests',
    'urllib', 'http', 'sqlalchemy', 'sqlite3', 'pymysql', 'mysql', 'PySide6', 'PyQt5',
    'QtCore', 'QtWidgets', 'QtGui',
}

@dataclass
class Finding:
    path: Path
    line: int
    column: int
    severity: str
    rule: str
    message: str
    source: str

    def render(self, root: Path) -> str:
        try:
            rel = self.path.relative_to(root)
        except ValueError:
            rel = self.path
        return f'{rel}:{self.line}:{self.column}: {self.severity} {self.rule} {self.message} :: {self.source.strip()}'

class MonkeyPatchVisitor(ast.NodeVisitor):
    def __init__(self, path: Path, root: Path, source: str):
        self.path = path
        self.root = root
        self.lines = source.splitlines()
        self.findings: list[Finding] = []

    def source_for(self, node: ast.AST) -> str:
        line = getattr(node, 'lineno', 0)
        if 1 <= int(line or 0) <= len(self.lines):
            return self.lines[int(line) - 1][:500]
        return ''

    def add(self, node: ast.AST, severity: str, rule: str, message: str) -> None:
        self.findings.append(Finding(
            self.path,
            int(getattr(node, 'lineno', 0) or 0),
            int(getattr(node, 'col_offset', 0) or 0) + 1,
            severity,
            rule,
            message,
            self.source_for(node),
        ))

    @staticmethod
    def dotted_name(node: ast.AST | None) -> str:
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            base = MonkeyPatchVisitor.dotted_name(node.value)
            return f'{base}.{node.attr}' if base else node.attr
        if isinstance(node, ast.Subscript):
            return MonkeyPatchVisitor.dotted_name(node.value) + '[]'
        return ''

    @staticmethod
    def literal_string(node: ast.AST | None) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        return ''

    def is_allowed_setattr(self, node: ast.Call) -> bool:
        if len(node.args) < 2:
            return False
        target = self.dotted_name(node.args[0])
        attr_name = self.literal_string(node.args[1])
        if target in INTENTIONAL_SETATTR_TARGET_NAMES:
            return True
        if target.startswith('self.') or target.startswith('app.') or target.startswith('record.'):
            return True
        if target == 'TrioDesktop':
            return True
        if target == 'Localization' and attr_name:
            return True
        return False

    def visit_Call(self, node: ast.Call) -> None:
        func = self.dotted_name(node.func)
        if func.endswith('monkeypatch.setattr'):
            self.add(node, 'HIGH', 'MP004', 'pytest/monkeypatch setattr call')
        elif func in {'patch', 'mock.patch', 'unittest.mock.patch', 'patch.object', 'mock.patch.object', 'unittest.mock.patch.object'}:
            self.add(node, 'LOW', 'MP005', 'mock patch helper call; review scope and cleanup')
        elif func == 'setattr' and not self.is_allowed_setattr(node):
            self.add(node, 'MEDIUM', 'MP003', 'setattr call on nonlocal or unknown target; review for monkeypatch behavior')
        self.generic_visit(node)

    def visit_Assign(self, node: ast.Assign) -> None:
        for target in node.targets:
            self.check_assignment_target(target, node)
        self.generic_visit(node)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        self.check_assignment_target(node.target, node)
        self.generic_visit(node)

    def check_assignment_target(self, target: ast.AST, owner: ast.AST) -> None:
        name = self.dotted_name(target)
        if not name:
            return
        if name.startswith('os.environ'):
            return
        if name in INTENTIONAL_MODULE_ASSIGNMENTS:
            return
        if name.startswith('sys.modules'):
            self.add(owner, 'HIGH', 'MP006', 'sys.modules mutation candidate')
            return
        root = name.split('.', 1)[0]
        if root in SUSPICIOUS_MODULE_ROOTS and not name.startswith(('self.', 'cls.')):
            self.add(owner, 'HIGH', 'MP001', f'possible runtime attribute monkeypatch of `{name}`')
            return
        if isinstance(target, ast.Subscript):
            base = self.dotted_name(target.value)
            key = self.literal_string(getattr(target, 'slice', None))
            if base in {'globals', 'locals', 'vars'} or base.endswith('globals'):
                if key in INTENTIONAL_GLOBAL_NAMES:
                    return
                self.add(owner, 'MEDIUM', 'MP002', 'dynamic globals/locals/vars namespace write')


def scan_file_text_fallback(path: Path, root: Path, source: str, reason: str) -> list[Finding]:
    """Conservative scanner for generated/asset-heavy files that can stall CPython AST."""
    findings: list[Finding] = []
    for index, line in enumerate(source.splitlines(), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        if 'monkeypatch.setattr' in stripped:
            findings.append(Finding(path, index, max(1, line.find('monkeypatch.setattr') + 1), 'HIGH', 'MP004', 'pytest/monkeypatch setattr call', line[:500]))
        if 'mock.patch' in stripped or 'patch.object' in stripped or 'unittest.mock.patch' in stripped:
            findings.append(Finding(path, index, 1, 'LOW', 'MP005', 'mock patch helper call; review scope and cleanup', line[:500]))
        if ('sys.modules[' in stripped or 'sys.modules.' in stripped) and '=' in stripped and 'setdefault' not in stripped and '.get(' not in stripped:
            findings.append(Finding(path, index, max(1, line.find('sys.modules') + 1), 'HIGH', 'MP006', 'sys.modules mutation candidate', line[:500]))
        if 'globals()[' in stripped and '=' in stripped:
            allowed = any(repr(name) in stripped or f'"{name}"' in stripped for name in INTENTIONAL_GLOBAL_NAMES)
            if not allowed:
                findings.append(Finding(path, index, max(1, line.find('globals()[') + 1), 'MEDIUM', 'MP002', f'dynamic globals namespace write; text fallback used because {reason}', line[:500]))
    return findings


def scan_file(path: Path, root: Path) -> list[Finding]:
    try:
        source = path.read_text(encoding='utf-8', errors='replace')
    except Exception as error:
        return [Finding(path, 0, 0, 'ERROR', 'MP000', f'could not read file: {type(error).__name__}: {error}', '')]
    max_line_length = max((len(line) for line in source.splitlines()), default=0)
    if max_line_length > 100000:
        return scan_file_text_fallback(path, root, source, f'max line length {max_line_length}')
    try:
        tree = ast.parse(source, filename=str(path))
    except Exception as error:
        return [Finding(path, 0, 0, 'ERROR', 'MP998', f'could not parse file: {type(error).__name__}: {error}', '')]
    visitor = MonkeyPatchVisitor(path, root, source)
    visitor.visit(tree)
    return visitor.findings


def iter_python_files(paths: Iterable[Path], root: Path) -> list[Path]:
    out: list[Path] = []
    for raw in paths:
        p = raw.resolve()
        if p.is_file() and p.suffix == '.py':
            out.append(p)
        elif p.is_dir():
            for child in p.rglob('*.py'):
                try:
                    parts = child.resolve().relative_to(root).parts
                except ValueError:
                    parts = child.resolve().parts
                if any(part in SKIP_DIR_NAMES for part in parts):
                    continue
                out.append(child.resolve())
    unique: list[Path] = []
    for p in out:
        if p not in unique:
            unique.append(p)
    return unique


def render(root: Path, files: list[Path], findings: list[Finding]) -> str:
    severity_counts = {'ERROR': 0, 'HIGH': 0, 'MEDIUM': 0, 'LOW': 0}
    rule_counts: dict[str, int] = {}
    for finding in findings:
        severity_counts[finding.severity] = severity_counts.get(finding.severity, 0) + 1
        rule_counts[finding.rule] = rule_counts.get(finding.rule, 0) + 1
    lines = [
        'MONKEY PATCH DETECTOR REPORT',
        '============================',
        '',
        f'Generated at: {_datetime.datetime.now().isoformat(timespec="seconds")}',
        f'Project root: {root}',
        f'Files scanned: {len(files)}',
        f'Findings: {len(findings)}',
        'Severity counts: ' + ', '.join(f'{key}={value}' for key, value in severity_counts.items()),
        'Rule counts: ' + (', '.join(f'{key}={value}' for key, value in sorted(rule_counts.items())) or '<none>'),
        '',
        'Rules:',
        '  MP001 assignment to suspicious module/class attribute',
        '  MP002 dynamic globals/locals/vars namespace write',
        '  MP003 setattr call on a nonlocal/unknown target',
        '  MP004 pytest monkeypatch setattr call',
        '  MP005 mock patch helper call',
        '  MP006 sys.modules mutation candidate',
        '',
        'Intentional app wiring ignored:',
        '  os.environ configuration writes',
        '  lifecycle metadata setattr on self/process/thread/daemon/record/app/page/view/dialog/widget',
        '  known runtime global settings updated through direct globals or setRuntimeGlobal()',
        '  known bottom-of-file TrioDesktop compatibility bindings',
        '',
        'Findings:',
    ]
    lines.extend([finding.render(root) for finding in sorted(findings, key=lambda item: (str(item.path), item.line, item.column, item.rule))] or ['No monkeypatch candidates found.'])
    lines.append('')
    return '\n'.join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description='Report possible monkeypatch/bypass patterns in Python source files.')
    parser.add_argument('--root', default='.')
    parser.add_argument('--output', default='MonkeyPatchDetector.txt')
    parser.add_argument('paths', nargs='*')
    args = parser.parse_args()
    root = Path(args.root).resolve()
    raw_paths = [Path(value) for value in args.paths] or [root / 'start.py', root / 'trio.py', root / 'triodesktop_embedded_data.py', root / 'hooks', root / 'languages.py']
    files = iter_python_files(raw_paths, root)
    findings: list[Finding] = []
    for file_path in files:
        findings.extend(scan_file(file_path, root))
    report = render(root, files, findings)
    output = Path(args.output)
    output = output if output.is_absolute() else root / output
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(report, encoding='utf-8')
    print(report)
    print(f'[MonkeyPatchDetector] Report written to {output}')
    return 1 if any(finding.severity in {'ERROR', 'HIGH'} for finding in findings) else 0

if __name__ == '__main__':
    code = main()
    try:
        sys.stdout.flush()
        sys.stderr.flush()
    finally:
        os._exit(int(code))
